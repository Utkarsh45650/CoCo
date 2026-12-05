"""Run with python -m coco.web.server from the project directory."""
import argparse
import hmac
import json
import logging
import mimetypes
import os
import re
import sqlite3
import subprocess
import time
import threading
from contextlib import closing
from datetime import date
from http import HTTPStatus
from http.cookies import SimpleCookie
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs, urlsplit
from wsgiref.simple_server import WSGIServer, make_server

from coco.display import face, reply_parts
from coco.web import admin, progress, replies, store, voice
from coco.audio.volume import speaker_volume
from coco.web.pairing import SpokenChallenge
from coco.web.errors import Problem, field, require

STATIC = Path(__file__).with_name("static")
DUMMY_HASH = store.password_hash("unused-password")
pairing = SpokenChallenge()

def day_value(value):
    try:
        return date.fromisoformat(value).isoformat()
    except (ValueError, TypeError):
        raise Problem(400, "Choose a valid date.")

def read_body(env, audio):
    content = "application/octet-stream" if audio else "application/json"
    require(env.get("CONTENT_TYPE","").split(";")[0] == content, 415, "Unsupported request format.")
    try:
        size = int(env.get("CONTENT_LENGTH") or 0)
    except ValueError:
        raise Problem(400,"Invalid request size.")
    require(0 < size <= (960000 if audio else 16384), 413, "Request too large or empty.")
    raw = env["wsgi.input"].read(size)
    if audio:
        require(len(raw) % 2 == 0, 400, "Invalid microphone recording.")
        return raw
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError):
        raise Problem(400, "Invalid JSON.")
    require(isinstance(data,dict), 400, "Invalid request.")
    return data

def account_fields(body):
    name = field(body, "name", 32, 2)
    require(re.fullmatch(r"[\w .-]+", name), 400, "Use letters, numbers, spaces, dots, dashes or underscores.")
    return name, field(body,"password",128,8,strip=False)

def handle(db, env, headers):
    path = env["PATH_INFO"]
    post = env["REQUEST_METHOD"] == "POST"
    require(post or env["REQUEST_METHOD"] == "GET", 405, "Unsupported method.")
    audio = path == "/api/audio"
    body = read_body(env, audio) if post else {}
    cookie = SimpleCookie()
    cookie.load(env.get("HTTP_COOKIE", ""))
    token = store.token_hash(cookie["coco"].value if "coco" in cookie else "")
    secure = "; Secure" if env["wsgi.url_scheme"] == "https" or os.getenv("COCO_HTTPS") == "1" else ""
    def set_cookie(value, age):
        headers.append(("Set-Cookie",f"coco={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}{secure}"))

    if path.startswith("/api/admin/"):
        return admin.handle(db, env, headers, cookie, body, secure)

    if path == "/api/setup" and not post:
        return {"available": db.execute("SELECT 1 FROM users LIMIT 1").fetchone() is None,
                "needs_pairing": bool(env.get("coco.wifi"))}
    if path == "/api/pair" and post:
        require(env.get("coco.wifi"), 403, "Open Coco on your Wi-Fi.")
        require(db.execute("SELECT 1 FROM users LIMIT 1").fetchone() is None,
                409, "Your family already has a parent account. Sign in.")
        challenge = pairing.issue()
        require(challenge, 429, "Wait a minute before requesting another code.")
        handle_id, code = challenge
        digits = ", ".join(code)
        try:
            voice.speak(f"Your parent setup code is {digits}. Again, {digits}.")
        except (OSError, RuntimeError):
            raise Problem(503, "Check Coco’s speaker, or use the setup code on the Pi.")
        return {"challenge": handle_id}
    if post and path == "/api/register":
        name, password = account_fields(body)
        if env.get("coco.wifi"):
            from coco.web.wifi import TLS_DIR
            expected = (TLS_DIR / "pairing-code.txt").read_text().strip()
            provided = field(body, "pairing", 64).lower()
            require(hmac.compare_digest(expected.encode(), provided.encode()) or
                    pairing.verify(body.get("challenge"), provided), 403,
                    "Check the parent setup code and try again.")
        try:
            user_id = db.execute("INSERT INTO users(name,password) VALUES(?,?)",
                                 (name,store.password_hash(password))).lastrowid
        except sqlite3.IntegrityError:
            raise Problem(409,"The parent account already exists. Sign in instead.")
        set_cookie(store.session(db,user_id),43200)
        return {}
    if post and path == "/api/login":
        name, password = field(body,"name",32), field(body,"password",128,strip=False)
        source = env.get("REMOTE_ADDR","local")
        now = time.time()
        db.execute("DELETE FROM attempts WHERE started < ?", (now-300,))
        attempt = db.execute("SELECT count FROM attempts WHERE source=?", (source,)).fetchone()
        require(not attempt or attempt[0] < 15,429,"Too many sign-in attempts. Try again in five minutes.")
        user = db.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()
        valid = store.matches(password, user["password"] if user else DUMMY_HASH)
        if not (valid and user and not user["paused"] and
                body.get("role") == ("parent" if user["parent"] is None else "child")):
            db.execute("INSERT INTO attempts VALUES(?,?,1) ON CONFLICT(source) DO UPDATE SET count=count+1",
                       (source,now))
            db.commit()
            raise Problem(401,"Check your mode, username and password, or ask your parent about access.")
        db.execute("DELETE FROM attempts WHERE source=?", (source,))
        set_cookie(store.session(db,user["id"]),43200)
        db.execute("DELETE FROM admin_sessions WHERE token=?", (admin.session_key(cookie),))
        if user["parent"]:
            store.event(db,user["id"],"Signed in")
            if user["voice"]:
                db.commit()
                voice.welcome(user["name"])
        return {}
    if post and path in ("/api/timer", "/api/done", "/api/remove", "/api/settings", "/api/logout"):
        db.execute("BEGIN IMMEDIATE")
    user = db.execute("""SELECT u.* FROM users u JOIN sessions s ON u.id=s.user
                         WHERE s.token=? AND s.expires>? AND u.paused=0""",(token,time.time())).fetchone()
    require(user,401,"Please sign in.")
    parent = user["parent"] is None
    if post and path == "/api/microphone":
        require(not parent and user["voice"],403,"Voice is unavailable.")
        require(type(body.get("active")) is bool,400,"Invalid microphone state.")
        face.microphone((token,field(body,"recording",64)),body["active"])
        return {}
    if post and path == "/api/play":
        require(not parent and user["voice"],403,"Voice is unavailable.")
        answer = voice.take_playback(token, field(body,"ticket",64))
        require(answer,409,"This spoken reply has expired.")
        try:
            voice.speak(answer)
        except Exception:
            logging.exception("Reply playback failed")
            raise Problem(503,"Check the Pi speaker. Your reply is shown in the app.")
        return {"played": True}
    if path == "/api/oled":
        require(parent, 403, "Parent access required.")
        return face.diagnostic(demo=post)
    if path == "/api/volume":
        require(parent, 403, "Parent access required.")
        percent = body.get("percent") if post else None
        if post:
            require(type(percent) is int and 0 <= percent <= 100, 400, "Choose a volume from 0 to 100.")
        try:
            return speaker_volume(percent)
        except (OSError, subprocess.SubprocessError, ValueError):
            raise Problem(503, "Speaker unavailable. Check the Pi’s audio output and try again.")
    if not post and path == "/api/dashboard":
        day = parse_qs(env.get("QUERY_STRING","")).get("day",[date.today().isoformat()])[0]
        return store.dashboard(db,user,day_value(day))
    require(post,404,"Page unavailable.")
    if path == "/api/logout":
        if not parent:
            progress.stop(db, user["id"])
        db.execute("DELETE FROM admin_sessions WHERE token=?", (admin.session_key(cookie),))
        db.execute("DELETE FROM sessions WHERE token=?", (token,))
        set_cookie("",0)
        return {}
    if path == "/api/children":
        require(parent,403,"Parent access required.")
        name, password = account_fields(body)
        try:
            child = db.execute("INSERT INTO users(name,password,parent) VALUES(?,?,?)",
                               (name,store.password_hash(password),user["id"])).lastrowid
        except sqlite3.IntegrityError:
            raise Problem(409,"That username is already in use.")
        store.event(db,child,"Profile created")
        return {"id":child}
    if path in ("/api/settings","/api/tasks","/api/remove"):
        require(parent,403,"Parent access required.")
    child_id = (body.get("child") if isinstance(body,dict) else None) if parent else user["id"]
    family_id = user["id"] if parent else user["parent"]
    require(type(child_id) is int,400,"Choose a child profile.")
    child = db.execute("SELECT * FROM users WHERE id=? AND parent=?", (child_id,family_id)).fetchone()
    require(child,404,"Child profile unavailable.")
    if path == "/api/settings":
        prompt = field(body,"prompt",1500,0)
        for flag in ("voice","paused"):
            require(type(body.get(flag)) is bool,400,"Invalid account setting.")
        db.execute("UPDATE users SET prompt=?, voice=?, paused=? WHERE id=?",
                   (prompt,body["voice"],body["paused"],child_id))
        if body.get("password"):
            password = field(body,"password",128,8,strip=False)
            db.execute("UPDATE users SET password=? WHERE id=?",(store.password_hash(password),child_id))
        if body["paused"] or body.get("password"):
            progress.stop(db, child_id)
            db.execute("DELETE FROM sessions WHERE user=?", (child_id,))
        store.event(db,child_id,"Parent updated settings")
    elif path == "/api/tasks":
        title = field(body,"title",120)
        db.execute("INSERT INTO tasks(child,day,title) VALUES(?,?,?)",(child_id,day_value(body.get("day")),title))
        store.event(db,child_id,"Assigned task · "+title)
    elif path in ("/api/done","/api/remove","/api/timer"):
        require(type(body.get("task")) is int,400,"Choose a task.")
        task = db.execute("SELECT * FROM tasks WHERE id=? AND child=?", (body["task"],child_id)).fetchone()
        require(task,404,"Task unavailable.")
        if path == "/api/timer":
            require(not parent,403,"Use child mode to start a task timer.")
            require(type(body.get("running")) is bool,400,"Choose start or pause.")
            if body["running"]:
                if progress.start(db,child_id,task):
                    store.event(db,child_id,"Started timer · "+task["title"])
            elif progress.stop(db,child_id,task["id"]):
                store.event(db,child_id,"Paused timer · "+task["title"])
        elif path == "/api/remove":
            progress.stop(db,child_id,task["id"])
            db.execute("DELETE FROM tasks WHERE id=?", (task["id"],))
            store.event(db,child_id,"Removed task · "+task["title"])
        else:
            require(parent or task["day"] == date.today().isoformat(),403,"Only today's tasks can be changed.")
            require(type(body.get("done")) is bool,400,"Invalid task status.")
            if task["done"] != body["done"]:
                if body["done"]:
                    progress.stop(db,child_id,task["id"])
                db.execute("UPDATE tasks SET done=? WHERE id=?", (body["done"],task["id"]))
                store.event(db,child_id,("Finished" if body["done"] else "Reopened")+" · "+task["title"])
    elif path in ("/api/chat","/api/audio"):
        require(not parent,403,"Sign in to child mode to talk with Coco.")
        if audio:
            require(child["voice"],403,"Your parent has turned voice off.")
            try:
                with face.showing("thinking"):
                    if env.get("HTTP_X_COCO_RECOGNITION") == "quick":
                        message, uncertain = voice.transcribe(body, quick=True)
                    else:
                        message, uncertain = voice.transcribe(body)
            except Exception:
                logging.warning("Local speech recognition failed", exc_info=True)
                raise Problem(503,"Speech recognition is unavailable. Check the Pi voice setup or type a message.")
            require(message,422,"I couldn’t hear any words. Try again.")
            if uncertain:
                return {"review": True, "message": message}
        else:
            message = field(body,"message",1000)
        tasks = list(db.execute("SELECT title,done FROM tasks WHERE child=? AND day=? ORDER BY id",
                                (child_id,date.today().isoformat())))
        with face.showing("thinking"):
            answer = replies.reply(message=message,name=user["name"],system_prompt=child["prompt"],tasks=tasks,session=token)
        store.event(db,child_id,"Talked with Coco" if audio else "Sent Coco a message")
        db.commit()
        played = False
        text, pose = reply_parts(answer)
        face.show_reply(pose)
        if child["voice"] and env.get("HTTP_X_COCO_PLAYBACK") == "deferred":
            return dict(message=message,reply=text,voice=True,played=False,ticket=voice.offer_playback(token,answer))
        if child["voice"]:
            try:
                voice.speak(answer)
                played = True
            except (OSError, RuntimeError):
                pass
        return dict(message=message,reply=text,played=played,voice=bool(child["voice"]))
    else:
        raise Problem(404,"Page unavailable.")
    return {}

def application(env,start):
    headers = [("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),
               ("Content-Security-Policy","default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")]
    path = env.get("PATH_INFO","/")
    status = 200
    try:
        host = env.get("HTTP_HOST", "")
        if not env.get("coco.wifi") and env.get("SERVER_NAME") in ("localhost", "127.0.0.1") and host:
            require(host.split(":")[0].lower() in ("localhost", "127.0.0.1"),
                    403, "Open Coco using its local address.")
        origin = env.get("HTTP_ORIGIN")
        if origin and env["REQUEST_METHOD"] == "POST":
            require(urlsplit(origin).netloc == host,403,"Use the same workspace to submit this request.")
        if path.startswith("/api/"):
            with closing(store.connect()) as db, db:
                payload = json.dumps(handle(db,env,headers)).encode()
            mime = "application/json"
        else:
            require(env["REQUEST_METHOD"] == "GET",405,"Unsupported method.")
            file = {"/":"index.html","/app.js":"app.js","/mic.js":"mic.js","/style.css":"style.css"}.get(path)
            if path in ("/admin", "/admin.js"):
                file = "admin.html" if path == "/admin" else "admin.js"
            require(file,404,"Page unavailable.")
            payload = (STATIC/file).read_bytes()
            mime = mimetypes.guess_type(file)[0] or "application/octet-stream"
    except Problem as err:
        status, payload, mime = err.status, json.dumps({"error":err.message}).encode(),"application/json"
    except Exception:
        logging.exception("Request failed")
        status, payload, mime = 500,b'{"error":"Coco could not finish that request."}',"application/json"
    start(f"{status} {HTTPStatus(status).phrase}",headers+[("Content-Type",mime),("Content-Length",str(len(payload)))])
    return [payload]

class Server(ThreadingMixIn, WSGIServer):
    daemon_threads = True

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host",default="127.0.0.1")
    parser.add_argument("--port",default=8080,type=int)
    args = parser.parse_args()
    replies.configure()
    store.initialize()
    from coco.display import face
    face.start()
    threading.Thread(target=voice.warm_recognition, daemon=True).start()
    with make_server(args.host,args.port,application,server_class=Server) as httpd:
        if os.getenv("COCO_WIFI_HTTPS") == "1":
            from coco.web.wifi import open_listener
            wifi = open_listener(application)
            threading.Thread(target=wifi.serve_forever, daemon=True).start()
        print(f"Coco is ready at http://{args.host}:{args.port}",flush=True)
        httpd.serve_forever()

