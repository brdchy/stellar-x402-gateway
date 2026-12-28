"""Read-only Testnet indexing plus the optional, fixed-purpose playground signer."""

import logging
import threading
import time
from functools import lru_cache

import httpx
from fastapi import HTTPException
from stellar_sdk.soroban_rpc import EventFilter

from sdk import stellar

log = logging.getLogger(__name__)


@lru_cache(maxsize=48)
def check_offer(path, asset, minute):
    with stellar.rpc() as server:
        return stellar.provider(server, path, asset)


@lru_cache(maxsize=512)
def confirmed(tx_hash, nonce, path, asset, amount, expires):
    q = {
        "nonce": nonce,
        "provider_id": path,
        "asset": asset,
        "amount": amount,
        "expires_at": expires,
    }
    with stellar.rpc() as server:
        return stellar.verify(server, tx_hash, q)


def market():
    params = {
        "selling_asset_type": "native",
        "buying_asset_type": "credit_alphanum4",
        "buying_asset_code": "USDC",
        "buying_asset_issuer": "GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN",
        "limit": 1,
    }
    data = (
        httpx.get("https://horizon.stellar.org/order_book", params=params, timeout=6)
        .raise_for_status()
        .json()
    )
    return {
        "pair": "XLM/USDC",
        "bid": data["bids"][0]["price"],
        "ask": data["asks"][0]["price"],
        "source": "Stellar DEX • public order book",
        "observed_at": int(time.time()),
    }


class Testnet:
    def __init__(self, store, key):
        self.store = store
        self.key = key
        self.lock = threading.Lock()
        self.last_payment = 0
        self.agent = key.public_key if key else stellar.DEPLOY["agent"]
        self.budgets = dict.fromkeys(stellar.ASSETS)
        self.ledger = None
        self.cursor = None
        self.updated = 0
        self.price = None

    def refresh(self):
        with stellar.rpc() as server:
            health = server.get_health()
            # Backfill recent contract events on startup. Skip unrelated invocations.
            start = max(
                health.oldest_ledger,
                self.ledger or health.latest_ledger - 17280,
                stellar.DEPLOY["deployLedger"],
            )
            events = server.get_events(
                start_ledger=None if self.cursor else start,
                cursor=self.cursor,
                filters=[EventFilter(contractIds=[stellar.CONTRACT])],
                limit=100,
            )
            for event in events.events:
                tx = event.transaction_hash
                if self.store.receipt(tx):
                    continue
                try:
                    validated = stellar.verify(server, tx)
                except stellar.InvalidProof:
                    continue
                with self.store.db(True) as db:
                    self.store.save(db, validated)
            self.cursor = events.cursor if len(events.events) == 100 else None
            self.ledger = events.latest_ledger
            self.budgets = {
                a: stellar.budget(server, self.agent, a) for a in stellar.ASSETS
            }
            self.updated = int(time.time())

    def watch(self, stop):
        while not stop.is_set():
            try:
                self.refresh()
            except Exception:
                log.exception("Testnet sync failed")
            if not self.price or time.time() - self.price["observed_at"] > 30:
                try:
                    self.price = market()
                except (httpx.HTTPError, ValueError, KeyError, IndexError):
                    log.warning("Order book refresh failed")
            stop.wait(10)

    def sponsor(self, nonce, token):
        if not self.key:
            raise HTTPException(403, "Use a funded Testnet client key")
        if not self.lock.acquire(blocking=False):
            raise HTTPException(429, "Playground wallet busy. Retry shortly")
        try:
            q, tx = self.store.lookup(nonce, token)
            if tx:
                return tx
            if q["asset"] != "XLM":
                raise HTTPException(403, "Playground sponsors XLM only")
            if time.monotonic() - self.last_payment < 4:
                raise HTTPException(429, "Playground rate limit")
            if q["expires_at"] < time.time() + 30:
                raise HTTPException(402, "Too close to expiry")
            self.last_payment = time.monotonic()
            tx = stellar.pay(self.key, q)
            with self.store.db(True) as db:
                db.execute("UPDATE quotes SET tx_hash=? WHERE nonce=?", (tx, nonce))
            return tx
        finally:
            self.lock.release()
