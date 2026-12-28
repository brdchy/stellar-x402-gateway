"""Reconcile the deployment manifest with the current Testnet RPC retention window."""

import hashlib

from sdk import stellar


def main():
    info = stellar.DEPLOY
    txs = {
        "upload": info["uploadTxHash"],
        "deploy": info["deployTxHash"],
        **info["transactions"],
        "e2e-budget": info["e2e"]["budget"],
        "e2e-payment": info["e2e"]["payment"],
    }
    with stellar.rpc() as server:
        assert server.get_network().passphrase == stellar.NETWORK
        code = server.get_contract_wasm(info["contractId"])
        assert hashlib.sha256(code).hexdigest() == info["wasmHash"]
        print("WASM verified", len(code), "bytes")
        for path in stellar.PRICES:
            for currency in stellar.ASSETS:
                stellar.provider(server, path, currency)
        print("All routes and merchant policies verified")
        for name, tx in txs.items():
            result = server.get_transaction(tx)
            if result.status != stellar.GetTransactionStatus.SUCCESS:
                raise RuntimeError(f"{name} missing from RPC history or failed")
            if name.startswith(("receipt-", "cli", "browser")) or name == "e2e-payment":
                receipt = stellar.verify(server, tx)
                stored = stellar.read(
                    server, "Receipt", stellar.scval.to_string(receipt["nonce"])
                )
                assert stored == {
                    **{k: v for k, v in receipt.items() if k != "tx_hash"},
                    "asset": stellar.ASSETS[receipt["asset"]],
                }
            print(name, result.ledger, tx, flush=True)
        print(f"{len(txs)} transactions verified")


if __name__ == "__main__":
    main()
