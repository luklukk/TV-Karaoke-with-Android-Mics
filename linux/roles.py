"""Who is in the room, and which guest is the boss with the mixer."""

import hmac
import secrets
import threading
import time

HOLD = 120  # Seconds a boss can be away before a connected singer takes over.


class Member:
    def __init__(self):
        self.sessions = set()
        self.left = time.monotonic()


class Roles:
    """The first guest to join becomes the boss. Guests are kept in joining order."""

    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self, boss=None):
        with self.lock:
            self.members = {boss: Member()} if boss else {}
            self.boss = boss

    def join(self, token=None):
        """Return the guest's private token. A returning guest keeps theirs."""
        with self.lock:
            if token not in self.members:
                token = secrets.token_urlsafe(24)
                self.members[token] = Member()
            if self.boss is None:
                self.boss = token
            return token

    def is_boss(self, token):
        boss = self.boss
        return bool(
            boss and token and hmac.compare_digest(token.encode(), boss.encode())
        )

    def connect(self, token, session):
        with self.lock:
            if token in self.members:
                self.members[token].sessions.add(session)

    def disconnect(self, token, session):
        with self.lock:
            member = self.members.get(token)
            if member and session in member.sessions:
                member.sessions.discard(session)
                member.left = time.monotonic()

    def tick(self):
        now = time.monotonic()
        with self.lock:
            gone = {
                token
                for token, member in self.members.items()
                if not member.sessions and now - member.left >= HOLD
            }
            if self.boss in gone:
                # Keep the role with an absent boss until somebody can take it.
                heir = next((t for t, m in self.members.items() if m.sessions), None)
                if heir:
                    self.boss = heir
            for token in gone - {self.boss}:
                del self.members[token]
