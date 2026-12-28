"""The only network we sign for is Stellar Testnet."""

import json
import os
import time
from pathlib import Path

from stellar_sdk import (
    Address,
    Keypair,
    Network,
    SorobanServer,
    TransactionBuilder,
    TransactionEnvelope,
    scval,
    xdr,
)
from stellar_sdk.client.requests_client import RequestsClient
from stellar_sdk.soroban_rpc import GetTransactionStatus, SendTransactionStatus

DEPLOY = json.loads(Path(__file__).with_name("deployment.json").read_text())
CONTRACT = DEPLOY["contractId"]
ASSETS = DEPLOY["assets"]
PAYEE = DEPLOY["deployer"]
NETWORK = Network.TESTNET_NETWORK_PASSPHRASE
PRICES = DEPLOY["prices"]
SCALE = 10_000_000


class PaymentError(Exception):
    """Payment was refused, failed or could not be confirmed."""


class InvalidProof(PaymentError):
    pass


def agent_key():
    path = os.getenv("ORBIT402_KEY_FILE")
    secret = Path(path).read_text().strip() if path else os.getenv("ORBIT402_SECRET")
    if not secret:
        return None
    try:
        return Keypair.from_secret(secret)
    except ValueError:
        raise PaymentError("Invalid Testnet seed") from None


def rpc():
    return SorobanServer(
        DEPLOY["rpcUrl"],
        client=RequestsClient(num_retries=1, request_timeout=8, post_timeout=10),
    )


def native(value):
    decoded = scval.to_native(value)
    if isinstance(decoded, dict):
        return {
            k: v.address if isinstance(v, Address) else v for k, v in decoded.items()
        }
    return decoded


def read(server, kind, *args):
    entry = server.get_contract_data(
        CONTRACT, scval.to_vec([scval.to_symbol(kind), *args])
    )
    if entry is None:
        return None
    return native(xdr.LedgerEntryData.from_xdr(entry.xdr).contract_data.val)


def budget(server, agent, asset):
    data = read(
        server, "Budget", scval.to_address(agent), scval.to_address(ASSETS[asset])
    )
    if data and data["day"] != int(time.time()) // 86400:
        data.update(spent_today=0, day=int(time.time()) // 86400)
    return data


def provider(server, path, asset):
    data = read(
        server, "Provider", scval.to_string(path), scval.to_address(ASSETS[asset])
    )
    if data != {
        "asset": ASSETS[asset],
        "owner": PAYEE,
        "payout": PAYEE,
        "price": PRICES[path],
    }:
        raise PaymentError("Provider differs from pinned deployment")
    if not read(server, "Merchant", scval.to_address(PAYEE), scval.to_address(PAYEE)):
        raise PaymentError("Merchant disabled")
    return data


def arguments(agent, q):
    return [
        scval.to_address(agent),
        scval.to_string(q["provider_id"]),
        scval.to_string(q["nonce"]),
        scval.to_address(ASSETS[q["asset"]]),
        scval.to_address(PAYEE),
        scval.to_int128(q["amount"]),
        scval.to_uint64(q["expires_at"]),
    ]


def submit(server, key: Keypair, method, args, expires):
    account = server.load_account(key.public_key)
    tx = (
        TransactionBuilder(account, NETWORK, base_fee=1000)
        .append_invoke_contract_function_op(CONTRACT, method, args)
        .add_time_bounds(0, expires)
        .build()
    )
    simulation = server.simulate_transaction(tx)
    if simulation.error:
        if "Error(Contract, #7)" in simulation.error:
            raise PaymentError("Daily limit exceeded")
        if "Error(Contract, #8)" in simulation.error:
            raise PaymentError("Nonce already used")
        if "Error(Contract, #9)" in simulation.error:
            raise PaymentError(
                "No budget for this asset. Set one with orbit402 budget --set"
            )
        raise PaymentError(
            "Simulation rejected: " + simulation.error.splitlines()[0][:200]
        )
    prepared = server.prepare_transaction(tx, simulation)
    if prepared.transaction.fee > 500_000:
        raise PaymentError("Network fee exceeds 0.05 XLM")
    prepared.sign(key)
    result = server.send_transaction(prepared)
    if result.status not in (
        SendTransactionStatus.PENDING,
        SendTransactionStatus.DUPLICATE,
    ):
        raise PaymentError(f"Stellar refused transaction {result.hash}")
    confirmed = server.poll_transaction(result.hash)
    if confirmed.status != GetTransactionStatus.SUCCESS:
        raise PaymentError(
            f"{confirmed.status.value} for {result.hash}. Check before retrying"
        )
    return result.hash


def set_budget(key, asset, limit):
    with rpc() as server:
        addr = scval.to_address(key.public_key)
        return submit(
            server,
            key,
            "set_agent_budget",
            [addr, addr, scval.to_address(ASSETS[asset]), scval.to_int128(limit)],
            int(time.time()) + 120,
        )


def pay(key, q):
    with rpc() as server:
        return submit(
            server, key, "record_receipt", arguments(key.public_key, q), q["expires_at"]
        )


def verify(server, tx_hash, q=None):
    """Require the exact direct invocation and committed receipt, never just a matching payment amount."""
    result = server.get_transaction(tx_hash)
    if result.status != GetTransactionStatus.SUCCESS or result.fee_bump:
        raise InvalidProof("Transaction not confirmed")
    envelope = TransactionEnvelope.from_xdr(result.envelope_xdr, NETWORK)
    tx = envelope.transaction
    agent = tx.source.account_id
    if (
        envelope.hash_hex() != tx_hash
        or len(tx.operations) != 1
        or tx.operations[0].source
    ):
        raise InvalidProof("Unexpected transaction envelope")
    fn = getattr(
        getattr(tx.operations[0], "host_function", None), "invoke_contract", None
    )
    if (
        fn is None
        or Address.from_xdr_sc_address(fn.contract_address).address != CONTRACT
        or fn.function_name.sc_symbol != b"record_receipt"
        or len(fn.args) != 7
    ):
        raise InvalidProof("Payment does not match quote")
    if q is None:
        # The indexer discovers the quote from the signed call. HTTP redemption
        # always supplies the original, independently stored challenge.
        _, path, nonce, sac, _, price, expiry = map(native, fn.args)
        asset = next((k for k, v in ASSETS.items() if v == sac.address), None)
        if not asset or PRICES.get(path) != price:
            raise InvalidProof("Unknown provider or asset")
        q = {
            "nonce": nonce,
            "provider_id": path,
            "asset": asset,
            "amount": price,
            "expires_at": expiry,
        }
    if fn.args != arguments(agent, q):
        raise InvalidProof("Payment does not match quote")
    meta = xdr.TransactionMeta.from_xdr(result.result_meta_xdr)
    receipt = native(meta.v4.soroban_meta.return_value)
    expected = {
        "agent": agent,
        "asset": ASSETS[q["asset"]],
        "payout": PAYEE,
        "provider_id": q["provider_id"],
        "amount": q["amount"],
        "nonce": q["nonce"],
        "ledger": result.ledger,
        "paid_at": result.create_at,
    }
    if not isinstance(receipt, dict) or any(
        receipt.get(k) != v for k, v in expected.items()
    ):
        raise InvalidProof("Receipt mismatch")
    return {**receipt, "asset": q["asset"], "tx_hash": tx_hash}
