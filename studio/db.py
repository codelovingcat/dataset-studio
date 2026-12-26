"""One private workspace per installation. PostgreSQL connection is backend-only."""

import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

SCHEMA = Path(__file__).with_name("schema.sql").read_text(encoding="utf8")


def uid():
    return uuid4().hex


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sha(value):
    return hashlib.sha256(value if isinstance(value, bytes) else value.encode()).hexdigest()


def password(value, salt=None):
    salt = salt or secrets.token_hex(16)
    key = hashlib.scrypt(
        value.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=3, maxmem=64 * 1024**2
    )
    return salt + "." + key.hex()


def check_password(typed, saved):
    return hmac.compare_digest(password(typed, saved.split(".")[0]), saved)


class Store:
    def __init__(self, root=None):
        self.url = os.getenv("STUDIO_DATABASE_URL", "") if root is None else ""
        self.root = Path(root or os.getenv("STUDIO_HOME", Path.home() / ".dataset-studio"))
        if not self.url:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            with self.connection() as c:
                c.executescript(SCHEMA)
        else:
            with self.connection() as c:
                c.execute("SELECT id FROM members LIMIT 1")

    @contextmanager
    def connection(self, write=False):
        if self.url:
            import psycopg
            from psycopg.rows import dict_row

            with psycopg.connect(
                self.url,
                row_factory=dict_row,
                prepare_threshold=None,
                sslmode=os.getenv("STUDIO_SSLMODE", "require"),
                connect_timeout=10,
            ) as c:
                c.execute("SET LOCAL search_path = dataset_studio, pg_catalog")
                if write:
                    c.execute("SELECT pg_advisory_xact_lock(93517008)")
                yield c
        else:
            c = sqlite3.connect(self.root / "studio.sqlite3", timeout=15)
            c.row_factory = sqlite3.Row
            try:
                c.execute("PRAGMA foreign_keys=ON")
                if write:
                    c.execute("BEGIN IMMEDIATE")
                with c:
                    yield c
            finally:
                c.close()

    @contextmanager
    def open(self, write=False):
        with self.connection(write) as conn:
            yield Transaction(conn, bool(self.url))


class Transaction:
    def __init__(self, conn, pg):
        self.conn, self.pg = conn, pg

    def sql(self, query, *args):
        return self.conn.execute(query.replace("?", "%s") if self.pg else query, args)

    def one(self, query, *args):
        row = self.sql(query, *args).fetchone()
        return dict(row) if row else None

    def all(self, query, *args):
        return [dict(r) for r in self.sql(query, *args).fetchall()]

    def audit(self, user, action, detail, dataset=None):
        self.sql(
            "INSERT INTO audit_events VALUES(?,?,?,?,?,?)",
            uid(),
            user["id"],
            dataset,
            now(),
            action,
            detail,
        )

    def login(self, user):
        token = secrets.token_urlsafe(32)
        self.sql("DELETE FROM sessions WHERE expires_at<=?", int(time.time()))
        self.sql("INSERT INTO sessions VALUES(?,?,?)", sha(token), user["id"], int(time.time()) + 43200)
        return token
