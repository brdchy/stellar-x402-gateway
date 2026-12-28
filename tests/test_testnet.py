"""Opt-in real network smoke test. A new Friendbot key lives in memory for one run."""

import json
import os

import httpx
import pytest
from stellar_sdk import Keypair

from sdk import Orbit402, PaymentError, stellar


@pytest.mark.skipif(
    not os.getenv("ORBIT402_E2E"), reason="requires Testnet gateway + Friendbot"
)
def test_new_agent(capsys):
    base = os.environ["ORBIT402_E2E"].rstrip("/")
    url = base + "/api/v1/price-feed"
    key = Keypair.random()
    with httpx.Client(timeout=60) as client:
        assert client.get(base + "/healthz").json()["network"] == "testnet"
        client.get(
            "https://friendbot.stellar.org", params={"addr": key.public_key}
        ).raise_for_status()
        cap = stellar.set_budget(key, "XLM", 10_000)
        response = client.get(url)
        assert response.status_code == 402
        q = json.loads(response.headers["X-Payment-Required"])
        Orbit402(key=key).validate(q, "/api/v1/price-feed")

        def headers(tx, quote=q):
            return {
                "X-Payment-Proof": json.dumps(
                    {"nonce": quote["nonce"], "token": quote["token"], "tx_hash": tx}
                )
            }

        assert client.get(url, headers=headers(cap)).status_code == 401
        tx = stellar.pay(key, q)
        response = client.get(url, headers=headers(tx))
        assert response.status_code == 200
        assert response.json()["receipt"]["agent"] == key.public_key
        assert client.get(url, headers=headers(tx)).status_code == 409
        next_quote = json.loads(client.get(url).headers["X-Payment-Required"])
        with pytest.raises(PaymentError, match="Nonce already used"):
            stellar.pay(key, q)
        Orbit402(key=key).validate(next_quote, "/api/v1/price-feed")
        assert client.get(url, headers=headers(tx, next_quote)).status_code == 401
        with pytest.raises(PaymentError, match="Daily limit exceeded"):
            stellar.pay(key, next_quote)
        with stellar.rpc() as server:
            assert (
                stellar.budget(server, key.public_key, "XLM")["spent_today"] == 10_000
            )
        with capsys.disabled():
            print(json.dumps({"agent": key.public_key, "budget": cap, "payment": tx}))
