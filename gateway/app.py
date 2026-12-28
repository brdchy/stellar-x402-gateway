"""Orbit402 HTTP server. Start with uvicorn gateway.app:app --port 3082."""

import json
import logging
import os
import re
import secrets
import threading
import time
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from stellar_sdk import Keypair

import dashboard
from sdk import stellar

from .chain import Testnet, check_offer, confirmed
from .store import Store

STATIC = Path(dashboard.__file__).parent
log = logging.getLogger(__name__)


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nonce: str = Field(pattern="^[a-f0-9]{32}$")
    token: str = Field(pattern="^[a-f0-9]{32}$")


class Proof(Credentials):
    tx_hash: str = Field(pattern="^[a-f0-9]{64}$")


def summary(text):
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    words = re.findall(r"\w{4,}", text.casefold())
    counts = Counter(words)

    def score(sentence):
        tokens = re.findall(r"\w{4,}", sentence.casefold())
        return sum(counts.get(w, 0) for w in tokens) / max(1, len(tokens))

    return {
        "summary": max(sentences, key=score)[:360],
        "sentences": len(sentences),
        "method": "extractive",
    }


def create_app(mode="demo", database=None, key=None, limit=1_000_000):
    if mode not in ("demo", "testnet"):
        raise ValueError("ORBIT402_MODE must be demo or testnet")
    store = Store(database or f"orbit402-{mode}.sqlite3", mode)
    live = Testnet(store, key) if mode == "testnet" else None

    @asynccontextmanager
    async def lifespan(app):
        stop = threading.Event()
        if live:
            worker = threading.Thread(target=live.watch, args=(stop,), daemon=True)
            worker.start()
        yield
        stop.set()

    app = FastAPI(title="Orbit402", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.store = store

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
            }
        )
        return response

    @app.get("/")
    def dashboard_page():
        return FileResponse(STATIC / "index.html")

    @app.get("/demo.mp4")
    def demo_video():
        return FileResponse(STATIC / "Orbit402-demo.mp4", media_type="video/mp4")

    @app.get("/static/{filename}")
    def static(filename: str):
        if (
            not re.fullmatch(r"[a-zA-Z0-9_-]+\.(css|js|svg|woff2)", filename)
            or not (STATIC / filename).is_file()
        ):
            raise HTTPException(404)
        return FileResponse(STATIC / filename)

    @app.get("/healthz")
    def health():
        return {"ok": True, "network": mode}

    @app.get("/status")
    def status():
        now = int(time.time())
        if live:
            budgets = live.budgets
        else:
            with store.db() as db:
                budgets = {
                    a: {"spent_today": store.total(db, a, now), "daily_limit": limit}
                    for a in stellar.ASSETS
                }
        return {
            "network": mode,
            "contract_id": stellar.CONTRACT,
            "recipient": stellar.PAYEE,
            "providers": stellar.PRICES,
            "assets": stellar.ASSETS,
            "agent": live.agent if live else "demo-agent",
            "budgets": budgets,
            "receipts": store.recent(),
            "ledger": live.ledger if live else None,
            "synced_at": live.updated if live else now,
            "playground": not live or bool(key),
        }

    @app.post("/playground/pay")
    def playground(body: Credentials, request: Request):
        if request.headers.get("X-Orbit402") != "playground":
            raise HTTPException(403, "Missing playground header")
        q, tx = store.lookup(body.nonce, body.token)
        if not tx:
            if live:
                try:
                    tx = live.sponsor(body.nonce, body.token)
                except HTTPException:
                    raise
                except stellar.PaymentError as exc:
                    raise HTTPException(402, str(exc)) from exc
                except Exception as exc:
                    log.exception("Payment failed")
                    raise HTTPException(503, "Stellar unavailable") from exc
            else:
                tx = store.demo_pay(q, limit)
        return {"tx_hash": tx, "network": mode}

    def require_payment(request: Request):
        """Payment middleware shared by every paid route, before handler execution."""
        path = request.url.path
        raw = request.headers.get("X-Payment-Proof")
        target = path + "?" + request.scope["query_string"].decode("latin-1")
        if len(target) > 4096:
            raise HTTPException(414, "Request too long")
        asset = request.headers.get("X-Asset", "XLM")
        if asset not in stellar.ASSETS:
            raise HTTPException(400, "Unsupported asset")
        if raw is None:
            if live:
                try:
                    check_offer(path, asset, int(time.time()) // 60)
                except Exception as exc:
                    raise HTTPException(503, "Offer unavailable") from exc
                if path.endswith("/price-feed") and (
                    not live.price or time.time() - live.price["observed_at"] > 300
                ):
                    raise HTTPException(503, "Order book not ready")
            q = {
                "amount": stellar.PRICES[path],
                "asset": asset,
                "asset_id": stellar.ASSETS[asset],
                "recipient": stellar.PAYEE,
                "contract_id": stellar.CONTRACT,
                "network": mode,
                "provider_id": path,
                "nonce": secrets.token_hex(16),
                "expires_at": int(time.time()) + 180,
            }
            quote = store.issue(q, target)
            raise HTTPException(
                402,
                "Payment Required",
                headers={
                    "X-Payment-Required": json.dumps(quote, separators=(",", ":"))
                },
            )
        try:
            proof = Proof.model_validate_json(raw)
        except ValidationError:
            raise HTTPException(401, "Invalid X-Payment-Proof") from None
        q, tx = store.lookup(proof.nonce, proof.token, target)
        if q["asset"] != asset or q["network"] != mode or (tx and tx != proof.tx_hash):
            raise HTTPException(401, "Quote mismatch")
        if live:
            try:
                r = confirmed(
                    proof.tx_hash, q["nonce"], path, asset, q["amount"], q["expires_at"]
                )
            except stellar.InvalidProof as exc:
                raise HTTPException(401, str(exc)) from exc
            except Exception as exc:
                log.exception("Verification failed")
                raise HTTPException(503, "RPC verification unavailable") from exc
        else:
            r = store.receipt(tx) if tx else None
            if not r or r["nonce"] != proof.nonce:
                raise HTTPException(401, "Invalid simulated transfer")
        store.consume(r)
        return r

    def serve(request: Request, receipt: Annotated[dict, Depends(require_payment)]):
        name = request.url.path.split("/")[-1]
        if name == "price-feed":
            data = (
                live.price
                if live
                else {
                    "pair": "XLM/USDC",
                    "bid": "0.1100",
                    "ask": "0.1102",
                    "source": "Demo fixture",
                }
            )
        elif name == "summarize":
            text = (
                request.query_params.get("text")
                or "Orbit402 charges agents per API request. Soroban enforces daily spending limits. Agents receive a verifiable payment receipt."
            )
            data = summary(text)
        elif name == "agent-audit":
            remaining = receipt["daily_limit"] - receipt["spent_today"]
            data = {
                "agent": receipt["agent"],
                "remaining": remaining,
                "asset": receipt["asset"],
                "resets_at": (receipt["paid_at"] // 86400 + 1) * 86400,
                "within_limit": remaining >= 0,
            }
        else:
            data = {
                "network": mode,
                "ledger": receipt["ledger"],
                "status": "operational",
                "contract": stellar.CONTRACT,
            }
        return {"data": data, "receipt": receipt, "network": mode}

    for path in stellar.PRICES:
        app.add_api_route(path, serve, methods=["GET"], name=path.rsplit("/", 1)[1])
    return app


def configured_app():
    mode = os.getenv("ORBIT402_MODE", "demo")
    path = os.getenv("ORBIT402_PLAYGROUND_KEY_FILE")
    key = (
        Keypair.from_secret(Path(path).read_text().strip())
        if mode == "testnet" and path
        else None
    )
    return create_app(mode, os.getenv("ORBIT402_DB"), key)


app = configured_app()
