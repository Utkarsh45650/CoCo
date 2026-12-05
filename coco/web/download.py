"""Serve the public Android installer to the Pi's Wi-Fi subnet."""
from wsgiref.simple_server import WSGIRequestHandler

from coco.web.store import ROOT
from coco.web.wifi import WifiServer


def installer(env, start):
    if env["PATH_INFO"] != "/Coco.apk":
        start("404 Not Found", [("Content-Length", "0")])
        return []
    if env["REQUEST_METHOD"] not in ("GET", "HEAD"):
        start("405 Method Not Allowed", [("Allow", "GET, HEAD"), ("Content-Length", "0")])
        return []
    apk = (ROOT / "data/android/Coco.apk").read_bytes()
    start("200 OK", [("Content-Type", "application/vnd.android.package-archive"),
                     ("Content-Disposition", 'attachment; filename="Coco.apk"'),
                     ("Content-Length", str(len(apk))), ("Cache-Control", "no-store"),
                     ("X-Content-Type-Options", "nosniff")])
    return [apk] if env["REQUEST_METHOD"] == "GET" else []


if __name__ == "__main__":
    with WifiServer(("", 8082), WSGIRequestHandler) as server:
        server.set_app(installer)
        server.serve_forever()
