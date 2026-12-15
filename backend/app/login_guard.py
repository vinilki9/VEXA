"""Bounded per-process login attempt throttle; shared gateway limits still required."""
import hashlib
from threading import Lock
from time import monotonic
from fastapi import HTTPException

class LoginGuard:
    def __init__(self, account_limit=8, total_limit=300, window=60, clock=monotonic):
        self.account_limit, self.total_limit, self.window = account_limit, total_limit, window
        self.clock = clock
        self.lock = Lock()
        self.start = None
        self.total = 0
        self.accounts = {}

    def allow(self, role, login):
        key = hashlib.sha256((role + ":" + login.strip().casefold()).encode()).digest()
        with self.lock:
            now = self.clock()
            if self.start is None or now - self.start >= self.window:
                self.start, self.total, self.accounts = now, 0, {}
            if self.total >= self.total_limit or self.accounts.get(key, 0) >= self.account_limit:
                return False
            self.total += 1
            self.accounts[key] = self.accounts.get(key, 0) + 1
            return True

_guard = LoginGuard()

def check_login_attempt(role, login):
    if not _guard.allow(role, login):
        raise HTTPException(429, "Слишком много попыток входа. Повторите позже.", headers={"Retry-After": "60"})
