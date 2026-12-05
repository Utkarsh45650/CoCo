import io
import json
import os
import tempfile
import unittest
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch

from coco.web import store
from coco.web.server import application


class UnitAdminTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db_path = str(self.root / "unit-a.db")
        env = patch.dict(os.environ, {"COCO_DB": self.db_path})
        env.start()
        self.addCleanup(env.stop)
        store.initialize()
        self.cookies = SimpleCookie()
        self.admin = {"password": "unit-only-password"}
        self.parent = {"name": "Family", "password": "family-password"}
        self.call("register", self.parent)
        self.child = {"name": "Jo", "password": "child-password"}
        self.child_id = self.call("children", self.child)["id"]

    def call(self, path, data=None, expected=200):
        raw = json.dumps(data).encode()
        env = {"PATH_INFO": "/api/" + path, "REQUEST_METHOD": "POST" if data is not None else "GET",
               "HTTP_COOKIE": self.cookies.output(header="", sep=";").strip(),
               "wsgi.url_scheme": "https", "CONTENT_TYPE": "application/json",
               "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw)}
        response = []
        def start(code, headers):
            response.append(int(code.split()[0]))
            for key, value in headers:
                if key == "Set-Cookie":
                    self.cookies.load(value)
        body = b"".join(application(env, start))
        self.assertEqual(response, [expected], body)
        return json.loads(body)

    def unlock(self):
        self.call("admin/enroll", dict(self.admin, parent_password=self.parent["password"]))
        view = self.call("admin/accounts")
        return view["unit"], view["families"][0]

    def test_nested_family_and_cascade(self):
        with closing(store.connect()) as db, db:
            store.session(db, self.child_id)
            db.execute("INSERT INTO tasks(child,day,title) VALUES(?,?,?)",
                       (self.child_id, "2026-12-05", "Read"))
        unit, parent = self.unlock()
        child = parent["children"][0]
        self.assertEqual(child["name"], "Jo")
        remove = dict(unit=unit, id=parent["id"], ref=parent["ref"], confirm=parent["name"],
                      children=[child["ref"]])
        self.call("admin/delete", dict(remove, unit="another-unit"), 409)
        self.call("admin/delete", dict(remove, confirm="incorrect"), 400)
        self.call("admin/delete", dict(remove, children=[]), 409)
        self.call("admin/delete", remove)
        self.call("dashboard", expected=401)
        self.assertEqual(self.call("admin/accounts")["families"], [])
        with closing(store.connect()) as db:
            for table in ("users", "sessions", "tasks", "events"):
                self.assertEqual(db.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.call("admin/logout", {})
        self.call("admin/login", self.admin)
        self.assertTrue(self.call("setup")["available"])

    def test_individual_child_and_stale_request(self):
        self.call("children", dict(self.child, name="Sam"))
        unit, parent = self.unlock()
        child = parent["children"][0]
        remove = dict(unit=unit, id=child["id"], ref=child["ref"], confirm=child["name"])
        self.call("admin/delete", remove)
        self.call("admin/delete", remove, 409)
        left = self.call("admin/accounts")["families"][0]
        self.assertEqual(left["name"], "Family")
        self.assertEqual([c["name"] for c in left["children"]], ["Sam"])

    def test_roles_and_unit_isolation(self):
        self.call("admin/accounts", expected=401)
        self.call("admin/enroll", dict(self.admin, parent_password="incorrect"), 403)
        self.unlock()
        with patch.dict(os.environ, {"COCO_DB": str(self.root / "unit-b.db")}):
            store.initialize()
            self.call("admin/accounts", expected=401)
            self.call("admin/enroll", dict(self.admin, parent_password=self.parent["password"]), 403)
        with patch("coco.web.voice.welcome"):
            self.call("login", dict(self.child, role="child"))
        self.call("admin/accounts", expected=401)
        self.call("admin/delete", {}, 401)
        self.call("admin/enroll", dict(self.admin, parent_password=self.parent["password"]), 409)
