"""Admission and resource limits. Quotas count attempts, not successful results."""
import math
import os
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


class Denied(Exception):
    """Only static, safe messages should reach the chat."""


@dataclass(frozen=True)
class Limits:
    users: frozenset[int] = frozenset()
    live: bool = False
    per_minute: int = 20
    daily: int = 5
    total: int = 20
    max_bytes: int = 18_000_000
    max_seconds: int = 1800
    parts: int = 10
    ttl: int = 86400

    @classmethod
    def from_env(cls):
        ids = os.getenv('ALLOWED_USER_IDS', '').split(',')
        return cls(users=frozenset(int(i) for i in ids if i.strip()),
                   live=os.getenv('ENABLE_PAID_PROVIDERS') == 'yes-I-accept-charges',
                   daily=int(os.getenv('DAILY_JOBS_PER_USER', '5')),
                   total=int(os.getenv('DAILY_JOBS_GLOBAL', '20')))


def allow(limits, owner, kind):
    if kind != 'private' or owner.user != owner.chat or owner.user not in limits.users:
        raise Denied('Private access only.')


def validate_audio(limits, size, seconds, mime):
    if not size or not 0 < size <= limits.max_bytes:
        raise Denied('Check the upload size. Maximum 18 MB per job.')
    if not seconds or not math.isfinite(seconds) or not 0 < seconds <= limits.max_seconds:
        raise Denied('Audio must be at most 30 minutes per job.')
    if not (mime or '').startswith('audio/'):
        raise Denied('Please send a voice note or an audio file.')


def parse_text(data):
    if len(data) > 200_000:
        raise Denied('Please send a smaller text file.')
    try:
        text = data.decode('utf-8-sig').strip()
    except UnicodeError:
        raise Denied('Please send UTF-8 text.') from None
    if not text or '\x00' in text or len(text) > 50_000:
        raise Denied('Please send 1 to 50,000 characters of plain text.')
    return text


class Budget:
    def __init__(self, db: Path, limits: Limits):
        self.db, self.limits = db, limits
        with closing(sqlite3.connect(db)) as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS usage (user INTEGER, kind TEXT, ts REAL)')

    def admit(self, user, now=None):
        self._take(user, 'update', now)

    def reserve(self, user, now=None):
        self._take(user, 'job', now)

    def _take(self, user, kind, now):
        now = time.time() if now is None else now
        day = now // 86400 * 86400
        with closing(sqlite3.connect(self.db, timeout=1)) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            conn.execute("DELETE FROM usage WHERE (kind='update' AND ts<=?) OR "
                         "(kind='job' AND ts<?)", (now - 60, day))
            count, total = conn.execute(
                'SELECT coalesce(sum(user=?),0),count(*) FROM usage WHERE kind=?',
                (user, kind)).fetchone()
            if kind == 'update' and count >= self.limits.per_minute:
                raise Denied('Please wait a minute before trying again.')
            if kind == 'job' and (count >= self.limits.daily or total >= self.limits.total):
                raise Denied('Daily processing limit reached. Resets at midnight UTC.')
            conn.execute('INSERT INTO usage VALUES (?,?,?)', (user, kind, now))
