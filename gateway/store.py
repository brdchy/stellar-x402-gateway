"""One database per network. No RPC calls inside SQLite write transactions."""

import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager

from fastapi import HTTPException


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Store:
    def __init__(self, path, mode):
        self.path = path
        with self.db() as db:
            db.executescript("""
              PRAGMA journal_mode=WAL;
              CREATE TABLE IF NOT EXISTS network(id INTEGER PRIMARY KEY,mode TEXT);
              CREATE TABLE IF NOT EXISTS quotes(
                nonce TEXT PRIMARY KEY, token_hash TEXT, request_hash TEXT, expires INTEGER,
                quote TEXT, tx_hash TEXT UNIQUE, consumed INTEGER DEFAULT 0);
              CREATE INDEX IF NOT EXISTS expired ON quotes(expires);
              CREATE TABLE IF NOT EXISTS receipts(
                tx_hash TEXT PRIMARY KEY, paid_at INTEGER, asset TEXT, amount INTEGER,
                receipt TEXT);
              CREATE INDEX IF NOT EXISTS chronological ON receipts(paid_at);
            """)
            db.execute("INSERT OR IGNORE INTO network VALUES(1,?)", (mode,))
            if db.execute("SELECT mode FROM network").fetchone()[0] != mode:
                raise ValueError("Use separate databases for demo and testnet")

    @contextmanager
    def db(self, write=False):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def issue(self, q, target):
        token = secrets.token_hex(16)
        with self.db(True) as db:
            db.execute(
                "DELETE FROM quotes WHERE expires < ?", (int(time.time()) - 600,)
            )
            db.execute(
                "INSERT INTO quotes(nonce,token_hash,request_hash,expires,quote) VALUES (?,?,?,?,?)",
                (
                    q["nonce"],
                    digest(token),
                    digest(target),
                    q["expires_at"],
                    json.dumps(q),
                ),
            )
        return {**q, "token": token}

    def lookup(self, nonce, token, target=None):
        with self.db() as db:
            row = db.execute("SELECT * FROM quotes WHERE nonce=?", (nonce,)).fetchone()
        if not row or not secrets.compare_digest(row["token_hash"], digest(token)):
            raise HTTPException(401, "Invalid challenge credentials")
        if row["consumed"]:
            raise HTTPException(409, "Proof already redeemed")
        if row["expires"] <= time.time():
            raise HTTPException(402, "Quote expired")
        if target is not None and row["request_hash"] != digest(target):
            raise HTTPException(401, "Request mismatch")
        return json.loads(row["quote"]), row["tx_hash"]

    @staticmethod
    def save(db, r):
        db.execute(
            "INSERT OR REPLACE INTO receipts VALUES (?,?,?,?,?)",
            (r["tx_hash"], r["paid_at"], r["asset"], r["amount"], json.dumps(r)),
        )

    def consume(self, r):
        with self.db(True) as db:
            changed = db.execute(
                """UPDATE quotes SET consumed=1,tx_hash=?
                WHERE nonce=? AND consumed=0 AND expires>? AND (tx_hash IS NULL OR tx_hash=?)""",
                (r["tx_hash"], r["nonce"], int(time.time()), r["tx_hash"]),
            )
            if not changed.rowcount:
                raise HTTPException(409, "Proof expired or already redeemed")
            self.save(db, r)

    @staticmethod
    def total(db, asset, now):
        return db.execute(
            "SELECT coalesce(sum(amount),0) FROM receipts WHERE asset=? AND paid_at>=?",
            (asset, now // 86400 * 86400),
        ).fetchone()[0]

    def demo_pay(self, q, limit):
        with self.db(True) as db:
            now = int(time.time())
            row = db.execute(
                "SELECT * FROM quotes WHERE nonce=?", (q["nonce"],)
            ).fetchone()
            if row["tx_hash"]:
                return row["tx_hash"]
            spent = self.total(db, q["asset"], now) + q["amount"]
            if spent > limit:
                raise HTTPException(402, "Daily limit exceeded")
            tx_hash = secrets.token_hex(32)
            receipt = {
                "tx_hash": tx_hash,
                "agent": "demo-agent",
                "paid_at": now,
                "asset": q["asset"],
                "nonce": q["nonce"],
                "amount": q["amount"],
                "payout": q["recipient"],
                "provider_id": q["provider_id"],
                "spent_today": spent,
                "daily_limit": limit,
                "ledger": None,
            }
            self.save(db, receipt)
            db.execute(
                "UPDATE quotes SET tx_hash=? WHERE nonce=?", (tx_hash, q["nonce"])
            )
            return tx_hash

    def receipt(self, tx_hash):
        with self.db() as db:
            row = db.execute(
                "SELECT receipt FROM receipts WHERE tx_hash=?", (tx_hash,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def recent(self):
        with self.db() as db:
            rows = db.execute(
                "SELECT receipt FROM receipts ORDER BY paid_at DESC,rowid DESC LIMIT 50"
            )
            return [json.loads(r[0]) for r in rows]
