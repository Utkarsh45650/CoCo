"""Threaded HTTPS listener for clients on the Pi's Wi-Fi subnet."""
import ipaddress
import socket
import ssl
import struct
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer

from coco.web.store import ROOT

TLS_DIR = ROOT / "data" / "wifi"
INTERFACE = b"wlan0"


class WifiHandler(WSGIRequestHandler):
    def setup(self):
        self.request.settimeout(15)
        self.request = self.server.tls.wrap_socket(self.request, server_side=True)
        super().setup()

    def get_environ(self):
        env = super().get_environ()
        env["HTTPS"] = "on"
        env["coco.wifi"] = True
        return env


class WifiServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, INTERFACE + b"\0")
        super().server_bind()

    def verify_request(self, request, client_address):
        import fcntl  # Linux interface ioctls
        iface = struct.pack("256s", INTERFACE)
        try:
            def interface_address(command):
                data = fcntl.ioctl(self.socket.fileno(), command, iface)
                return socket.inet_ntoa(data[20:24])
            subnet = ipaddress.IPv4Network(
                (interface_address(0x8915), interface_address(0x891b)), strict=False)
            return ipaddress.IPv4Address(client_address[0]) in subnet
        except OSError:
            return False


def open_listener(app):
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(TLS_DIR / "server.crt", TLS_DIR / "server.key")
    server = WifiServer(("", 8443), WifiHandler)
    server.tls = tls
    server.set_app(app)
    return server
