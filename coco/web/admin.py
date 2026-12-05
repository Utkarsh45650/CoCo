"""Admin access belongs to the local unit and outlives family accounts."""
import hashlib
import secrets
import time

from coco.web import store
from coco.web.errors import Problem, field, require


def session_key(cookie):
    value = cookie["coco_admin"].value if "coco_admin" in cookie else ""
    return store.token_hash(value)


def account_ref(unit, user):
    # The salted password hash differentiates deleted and recreated SQLite IDs.
    return hashlib.sha256(f"{unit}/{user['id']}/{user['password']}".encode()).hexdigest()


def handle(db, env, headers, cookie, body, secure):
    action = env["PATH_INFO"].removeprefix("/api/admin/")
    post = env["REQUEST_METHOD"] == "POST"
    if post:
        db.execute("BEGIN IMMEDIATE")
    unit = db.execute("SELECT unit,password FROM unit_admin").fetchone()
    key = session_key(cookie)
    now = time.time()

    def cookie_header(value, age):
        headers.append(("Set-Cookie", f"coco_admin={value}; Path=/api; HttpOnly; SameSite=Strict; Max-Age={age}{secure}"))

    if action == "status" and not post:
        return {"configured": unit["password"] is not None, "unit": unit["unit"]}
    if action == "logout" and post:
        db.execute("DELETE FROM admin_sessions WHERE token=?", (key,))
        cookie_header("", 0)
        return {}
    if action in ("enroll", "login") and post:
        password = field(body, "password", 128, 8, strip=False)
        source = "admin:" + env.get("REMOTE_ADDR", "local")
        db.execute("DELETE FROM attempts WHERE started < ?", (now - 300,))
        count = db.execute("SELECT count FROM attempts WHERE source=?", (source,)).fetchone()
        require(not count or count[0] < 10, 429, "Try again in five minutes.")
        if action == "enroll":
            require(unit["password"] is None, 409, "The unit admin password is already set.")
            family_token = store.token_hash(cookie["coco"].value if "coco" in cookie else "")
            parent = db.execute("""SELECT u.password FROM users u JOIN sessions s ON s.user=u.id
                WHERE u.parent IS NULL AND s.token=? AND s.expires>?""", (family_token, now)).fetchone()
            require(parent, 403, "Sign in as the parent on this unit to set up admin access.")
            current = field(body, "parent_password", 128, strip=False)
            valid = store.matches(current, parent["password"])
            require(password != current, 400, "Choose a separate unit admin password.")
        else:
            require(unit["password"] is not None, 403, "Set up admin access from the parent account first.")
            valid = store.matches(password, unit["password"])
        if not valid:
            db.execute("""INSERT INTO attempts VALUES(?,?,1) ON CONFLICT(source)
                          DO UPDATE SET count=count+1""", (source, now))
            db.commit()
            raise Problem(403, "Check the password and try again.")
        if action == "enroll":
            db.execute("UPDATE unit_admin SET password=?", (store.password_hash(password),))
        db.execute("DELETE FROM attempts WHERE source=?", (source,))
        db.execute("DELETE FROM admin_sessions WHERE expires<=? OR token=?", (now, key))
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO admin_sessions VALUES(?,?)", (store.token_hash(token), now + 900))
        cookie_header(token, 900)
        return {}

    require(db.execute("SELECT 1 FROM admin_sessions WHERE token=? AND expires>?",
                       (key, now)).fetchone(), 401, "Sign in to unit admin.")
    if action == "accounts" and not post:
        families = {}
        for row in db.execute("SELECT id,parent,name,password FROM users ORDER BY parent IS NOT NULL,name"):
            item = {"name": row["name"], "id": row["id"], "ref": account_ref(unit["unit"], row)}
            if row["parent"] is None:
                families[row["id"]] = dict(item, children=[])
            else:
                families[row["parent"]]["children"].append(item)
        return {"unit": unit["unit"], "families": list(families.values())}
    if action == "delete" and post:
        require(body.get("unit") == unit["unit"], 409, "This request belongs to a different Coco unit.")
        require(type(body.get("id")) is int, 400, "Choose an account.")
        user = db.execute("SELECT id,parent,name,password FROM users WHERE id=?", (body["id"],)).fetchone()
        require(user and body.get("ref") == account_ref(unit["unit"], user), 409,
                "The account has changed. Reload the account list.")
        require(body.get("confirm") == user["name"], 400, "Type the account name to confirm.")
        if user["parent"] is None:
            children = db.execute("SELECT id,password FROM users WHERE parent=?", (user["id"],))
            expected = sorted(account_ref(unit["unit"], child) for child in children)
            require(body.get("children") == expected, 409, "The child list has changed. Reload before deleting.")
        db.execute("DELETE FROM users WHERE id=?", (user["id"],))
        return {}
    raise Problem(404, "Admin action unavailable.")
