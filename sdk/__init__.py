"""Small synchronous Orbit402 client. Secrets never go into HTTP requests."""

import json
import re
import time

import httpx
from stellar_sdk import Keypair

from .stellar import ASSETS, CONTRACT, PAYEE, PRICES, PaymentError, pay


class Orbit402:
    def __init__(
        self,
        *,
        key: Keypair | None = None,
        asset="XLM",
        max_amount=30_000,
        transport=None,
    ):
        if asset not in ASSETS:
            raise ValueError("Unsupported asset")
        self.key = key
        self.asset = asset
        self.max_amount = max_amount
        self.transport = transport

    def validate(self, q, path):
        if (
            not isinstance(q, dict)
            or path not in PRICES
            or q.get("provider_id") != path
            or q.get("asset") != self.asset
            or q.get("asset_id") != ASSETS[self.asset]
            or q.get("recipient") != PAYEE
            or q.get("contract_id") != CONTRACT
            or q.get("network") not in ("demo", "testnet")
            or (self.key and q["network"] != "testnet")
            or type(q.get("amount")) is not int
            or q["amount"] != PRICES[path]
            or q["amount"] > self.max_amount
            or type(q.get("expires_at")) is not int
            or not time.time() + 10 < q["expires_at"] <= time.time() + 310
            or not all(
                isinstance(q.get(k), str) and re.fullmatch(r"[a-f0-9]{32}", q[k])
                for k in ("nonce", "token")
            )
        ):
            raise PaymentError("Quote violates deployment, expiry or price policy")

    def call(self, url, *, trace=None):
        def event(step):
            if trace:
                trace(step)

        with httpx.Client(timeout=60, transport=self.transport) as client:
            event("GET")
            response = client.get(url, headers={"X-Asset": self.asset})
            if response.status_code != 402:
                response.raise_for_status()
                return response.json()
            event("402 Payment Required")
            q = json.loads(response.headers["X-Payment-Required"])
            self.validate(q, response.url.path)
            proof = {"nonce": q["nonce"], "token": q["token"]}
            if self.key:
                tx_hash = pay(self.key, q)
            else:
                endpoint = response.url.copy_with(path="/playground/pay", query=None)
                result = client.post(
                    endpoint, json=proof, headers={"X-Orbit402": "playground"}
                )
                if result.is_error:
                    raise PaymentError(
                        result.json().get("detail", "Wallet unavailable")
                    )
                tx_hash = result.json()["tx_hash"]
            event(f"{q['network']} tx {tx_hash}")
            proof["tx_hash"] = tx_hash
            event("X-Payment-Proof")
            result = client.get(
                url,
                headers={"X-Payment-Proof": json.dumps(proof), "X-Asset": self.asset},
            )
            result.raise_for_status()
            event("200 OK")
            return result.json()


__all__ = ["Orbit402", "PaymentError"]
