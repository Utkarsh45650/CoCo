"""Short-lived first-parent challenge, bound to the requesting browser."""
import hmac
import secrets
import threading
import time


class SpokenChallenge:
    def __init__(self):
        self.lock = threading.Lock()
        self.handle = self.code = ""
        self.created = float("-inf")
        self.attempts = 0

    def issue(self):
        with self.lock:
            now = time.monotonic()
            if now - self.created < 60:
                return None
            self.created = now
            self.handle = secrets.token_urlsafe(24)
            self.code = f"{secrets.randbelow(1000000):06d}"
            self.attempts = 5
            return self.handle, self.code

    def verify(self, handle, code):
        with self.lock:
            if (not isinstance(handle, str) or handle != self.handle or
                    self.attempts <= 0 or time.monotonic() - self.created >= 180):
                return False
            self.attempts -= 1
            if not hmac.compare_digest(code.encode(), self.code.encode()):
                return False
            self.attempts = 0
            return True
