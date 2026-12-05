"""Local family data. Each request owns its SQLite transaction."""
import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from datetime import date, datetime
from pathlib import Path
from coco.web import progress

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
 parent INTEGER REFERENCES users(id), password TEXT NOT NULL,
 paused INTEGER DEFAULT 0, voice INTEGER DEFAULT 1, prompt TEXT DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS one_parent ON users((1)) WHERE parent IS NULL;
CREATE TABLE IF NOT EXISTS sessions(
 token TEXT PRIMARY KEY, user INTEGER REFERENCES users(id), expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(
 id INTEGER PRIMARY KEY, child INTEGER REFERENCES users(id), day TEXT NOT NULL,
 title TEXT NOT NULL, done INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS tasks_by_day ON tasks(child,day);
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY, child INTEGER REFERENCES users(id), day TEXT NOT NULL,
 clock TEXT NOT NULL, detail TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_by_day ON events(child,day);
CREATE TABLE IF NOT EXISTS attempts(source TEXT PRIMARY KEY, started REAL, count INTEGER);
CREATE TABLE IF NOT EXISTS unit_admin(
 singleton INTEGER PRIMARY KEY CHECK(singleton=1), unit TEXT NOT NULL, password TEXT);
INSERT OR IGNORE INTO unit_admin(singleton,unit) VALUES(1,lower(hex(randomblob(16))));
CREATE TABLE IF NOT EXISTS admin_sessions(token TEXT PRIMARY KEY, expires REAL NOT NULL);
CREATE TRIGGER IF NOT EXISTS delete_family_records BEFORE DELETE ON users BEGIN
 DELETE FROM sessions WHERE user=OLD.id OR user IN (SELECT id FROM users WHERE parent=OLD.id);
 DELETE FROM tasks WHERE child=OLD.id OR child IN (SELECT id FROM users WHERE parent=OLD.id);
 DELETE FROM events WHERE child=OLD.id OR child IN (SELECT id FROM users WHERE parent=OLD.id);
 DELETE FROM users WHERE parent=OLD.id;
END;
"""

def connect():
    path = Path(os.environ.get("COCO_DB", ROOT / "data" / "family.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=8)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db

def initialize():
    db = connect()
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA + progress.SCHEMA)
    finally:
        db.close()

def password_hash(value, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(value.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return salt + "." + digest.hex()

def matches(value, stored):
    return hmac.compare_digest(password_hash(value, stored.split(".")[0]), stored)

def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()

def session(db, user):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires<=?", (time.time(),))
    db.execute("INSERT INTO sessions VALUES(?,?,?)", (token_hash(token), user, time.time()+43200))
    return token

def event(db, child, detail):
    now = datetime.now()
    db.execute("INSERT INTO events(child,day,clock,detail) VALUES(?,?,?,?)",
               (child, now.date().isoformat(), now.strftime("%H:%M"), detail))

def profile(row):
    return {key:row[key] for key in ("id","name","paused","voice","prompt")}

def dashboard(db, user, day):
    parent = user["parent"] is None
    children = db.execute("SELECT * FROM users WHERE parent=? ORDER BY name",
                          (user["id"],)).fetchall() if parent else [user]
    result = []
    for child in children:
        child_id = child["id"]
        tasks = db.execute("SELECT id,title,done FROM tasks WHERE child=? AND day=? ORDER BY id",
                           (child_id, day))
        events = db.execute("SELECT clock,detail FROM events WHERE child=? AND day=? ORDER BY id DESC",
                            (child_id, day))
        item = profile(child)
        if not parent:
            item.pop("prompt")
        result.append(dict(item, tasks=list(map(dict,tasks)), events=list(map(dict,events)),
                           progress=progress.summary(db,child_id,day)))
    return dict(name=user["name"], role="parent" if parent else "child", children=result,
                day=day, today=date.today().isoformat())

