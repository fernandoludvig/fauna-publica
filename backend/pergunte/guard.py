"""What keeps a public page from spending the owner's money.

Budget: a daily cap (Brasília day) where a request reserves its worst-case cost
before calling the model and settles the real cost after, so concurrent requests
near the cap cannot both get through. RateLimiter: questions per visitor per day,
keyed by a salted hash of the IP. AnswerCache: a repeated question costs nothing.
"""

import hashlib
import json
import os
import re
import sqlite3
import threading
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterator
from zoneinfo import ZoneInfo

TZ = "America/Sao_Paulo"
STALE_RESERVATION = timedelta(minutes=10)  # a request that crashed mid-flight stops holding budget
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _lock_for(path: Path) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(str(Path(path).resolve()), threading.Lock())


class _Store:
    def __init__(self, path: Path, now: Callable[[], datetime], tz: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.now = now
        self.tz = ZoneInfo(tz)
        self.lock = _lock_for(self.path)
        with self._conn() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS spend (id TEXT PRIMARY KEY, day TEXT, usd REAL, pending INTEGER, at TEXT);
                CREATE TABLE IF NOT EXISTS visits (day TEXT, ip_hash TEXT, n INTEGER, PRIMARY KEY (day, ip_hash));
                CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, result TEXT);
                """
            )

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        # sqlite3's own context manager commits but never closes; close every connection
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        """Read-then-write under BEGIN IMMEDIATE, so other processes (uvicorn --workers) wait their turn."""
        with self.lock, self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK")
                raise

    def day(self) -> str:
        return self.now().astimezone(self.tz).date().isoformat()


class Budget(_Store):
    def __init__(self, path: Path, cap_usd: float = 0.90, tz: str = TZ, now: Callable[[], datetime] = _utcnow):
        if cap_usd >= 1.0:
            raise ValueError("the daily cap must stay below US$ 1.00")
        super().__init__(path, now, tz)
        self.cap = cap_usd

    def _committed(self, c: sqlite3.Connection) -> float:
        cutoff = (self.now() - STALE_RESERVATION).isoformat()
        row = c.execute(
            "SELECT coalesce(sum(usd), 0) FROM spend WHERE day = ? AND (pending = 0 OR at >= ?)",
            (self.day(), cutoff),
        ).fetchone()
        return row[0]

    def reserve(self, estimate_usd: float) -> str | None:
        with self._write() as c:
            if self._committed(c) + estimate_usd > self.cap + 1e-12:
                return None
            rid = uuid.uuid4().hex
            c.execute("INSERT INTO spend VALUES (?, ?, ?, 1, ?)", (rid, self.day(), estimate_usd, self.now().isoformat()))
            return rid

    def settle(self, reservation_id: str, actual_usd: float) -> None:
        with self._write() as c:
            c.execute("UPDATE spend SET usd = ?, pending = 0 WHERE id = ?", (actual_usd, reservation_id))

    def spent_today(self) -> float:
        with self._conn() as c:
            return c.execute("SELECT coalesce(sum(usd), 0) FROM spend WHERE day = ? AND pending = 0", (self.day(),)).fetchone()[0]


class RateLimiter(_Store):
    def __init__(self, path: Path, per_ip_per_day: int = 20, tz: str = TZ, now: Callable[[], datetime] = _utcnow, salt: str | None = None):
        super().__init__(path, now, tz)
        self.limit = per_ip_per_day
        self.salt = salt if salt is not None else os.environ.get("IP_HASH_SALT", "")

    def allow(self, ip: str) -> bool:
        h = hashlib.sha256(f"{self.salt}:{ip}".encode()).hexdigest()
        with self._write() as c:
            day = self.day()
            row = c.execute("SELECT n FROM visits WHERE day = ? AND ip_hash = ?", (day, h)).fetchone()
            n = row[0] if row else 0
            if n >= self.limit:
                return False
            c.execute("INSERT OR REPLACE INTO visits VALUES (?, ?, ?)", (day, h, n + 1))
            return True


def normalize_question(q: str) -> str:
    q = unicodedata.normalize("NFKD", q.lower())
    q = "".join(ch for ch in q if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", q).strip()


class AnswerCache(_Store):
    """`namespace` is the loaded period: a reload with new months starts a fresh cache."""

    def __init__(self, path: Path, namespace: str = "", tz: str = TZ, now: Callable[[], datetime] = _utcnow):
        super().__init__(path, now, tz)
        self.namespace = namespace

    def _key(self, question: str, agente: str = "") -> str:
        prefix = f"{self.namespace}|{agente}" if agente else self.namespace
        return f"{prefix}|{normalize_question(question)}"

    def get(self, question: str, agente: str = "") -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT result FROM answers WHERE key = ?", (self._key(question, agente),)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, question: str, result: dict, agente: str = "") -> None:
        with self._write() as c:
            c.execute("INSERT OR REPLACE INTO answers VALUES (?, ?)", (self._key(question, agente), json.dumps(result, ensure_ascii=False)))
