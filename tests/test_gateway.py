import json
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import httpx
import pytest
import uvicorn

from gateway.app import create_app
from sdk import Orbit402, PaymentError, stellar

PATH = "/api/v1/price-feed"


@contextmanager
def serve(database, limit=10000):
    app = create_app(database=database, limit=limit)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(500):
                if server.started:
                    break
                time.sleep(0.01)
            assert server.started
            with httpx.Client(base_url=url, timeout=10) as client:
                yield client, app.state.store
        finally:
            server.should_exit = True
            thread.join(5)


def challenge(client, path=PATH):
    response = client.get(path)
    assert response.status_code == 402
    return json.loads(response.headers["X-Payment-Required"])


def pay(client, q):
    return client.post(
        "/playground/pay", json=credentials(q), headers={"X-Orbit402": "playground"}
    )


def credentials(q):
    return {k: q[k] for k in ("nonce", "token")}


def proof(q, tx):
    return {"X-Payment-Proof": json.dumps({**credentials(q), "tx_hash": tx})}


def test_full_flow_and_restart(tmp_path):
    path = tmp_path / "orbit.db"
    with serve(path) as (c, _):
        q = challenge(c)
        assert c.get(PATH, headers=proof(q, "0" * 64)).status_code == 401
        assert c.get(PATH, headers={"X-Payment-Proof": "{}"}).status_code == 401
        tx = pay(c, q).json()["tx_hash"]
        assert pay(c, q).json()["tx_hash"] == tx
        headers = proof(q, tx)
        assert c.get(PATH + "?other", headers=headers).status_code == 401
        assert (
            c.get(PATH, headers=proof({**q, "token": "0" * 32}, tx)).status_code == 401
        )
        assert c.get(PATH, headers={**headers, "X-Asset": "EURC"}).status_code == 401
        assert c.get(PATH, headers=proof(challenge(c), tx)).status_code == 401
        response = c.get(PATH, headers=headers)
        assert response.status_code == 200
        assert response.json()["receipt"]["spent_today"] == 10000
        assert c.get(PATH, headers=headers).status_code == 409
        assert pay(c, challenge(c)).json()["detail"] == "Daily limit exceeded"
    with serve(path) as (c, _):
        assert c.get(PATH, headers=headers).status_code == 409
        assert pay(c, challenge(c)).status_code == 402
        assert len(c.get("/status").json()["receipts"]) == 1


def test_concurrent_redemption_and_daily_cap(tmp_path):
    with (
        serve(tmp_path / "race.db") as (c, _),
        ThreadPoolExecutor(max_workers=8) as pool,
    ):
        quotes = [challenge(c) for _ in range(16)]
        payments = list(pool.map(lambda q: pay(c, q), quotes))
        assert sorted(p.status_code for p in payments) == [200] + [402] * 15
        i = next(i for i, p in enumerate(payments) if p.is_success)
        headers = proof(quotes[i], payments[i].json()["tx_hash"])
        codes = list(
            pool.map(lambda _: c.get(PATH, headers=headers).status_code, range(32))
        )
        assert sorted(codes) == [200] + [409] * 31


def test_expired_before_or_after_payment(tmp_path):
    with serve(tmp_path / "expiry.db") as (c, store):
        q = challenge(c)
        tx = pay(c, q).json()["tx_hash"]
        with store.db() as db:
            db.execute("UPDATE quotes SET expires=0")
        assert c.get(PATH, headers=proof(q, tx)).status_code == 402
        assert pay(c, q).status_code == 402


def test_all_endpoints_sdk_budget_and_assets(tmp_path):
    with serve(tmp_path / "sdk.db", limit=65000) as (c, _):
        for asset in stellar.ASSETS:
            agent = Orbit402(asset=asset)
            for path, amount in stellar.PRICES.items():
                events = []
                data = agent.call(str(c.base_url.join(path)), trace=events.append)
                assert data["receipt"]["amount"] == amount
                assert data["receipt"]["asset"] == asset
                assert events[0] == "GET" and events[-1] == "200 OK"
            with pytest.raises(PaymentError, match="Daily limit"):
                agent.call(str(c.base_url.join(PATH)))
        assert c.get(PATH, headers={"X-Asset": "fake"}).status_code == 400


@pytest.mark.parametrize(
    "changes",
    [
        {"amount": 1},
        {"recipient": "unexpected"},
        {"asset_id": "other"},
        {"contract_id": "other"},
        {"network": "mainnet"},
        {"provider_id": "/api/v1/summarize"},
        {"expires_at": 1},
    ],
)
def test_signing_policy(changes):
    agent = Orbit402()
    q = {
        "amount": 10000,
        "recipient": stellar.PAYEE,
        "contract_id": stellar.CONTRACT,
        "asset": "XLM",
        "asset_id": stellar.ASSETS["XLM"],
        "provider_id": PATH,
        "network": "testnet",
        "expires_at": int(time.time()) + 180,
        "nonce": "a" * 32,
        "token": "b" * 32,
    }
    agent.validate(q, PATH)
    with pytest.raises(PaymentError):
        agent.validate({**q, **changes}, PATH)
    with pytest.raises(PaymentError):
        Orbit402(max_amount=9999).validate(q, PATH)


def test_database_cannot_mix_networks(tmp_path):
    db = tmp_path / "shared.db"
    create_app(database=db)
    with pytest.raises(ValueError, match="separate databases"):
        create_app("testnet", database=db)
