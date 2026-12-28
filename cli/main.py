import argparse
import json
import os
import sys
from decimal import Decimal

import httpx
from stellar_sdk.exceptions import SdkError

from sdk import Orbit402, PaymentError
from sdk.stellar import ASSETS, SCALE, agent_key, budget, rpc, set_budget


def units(text):
    amount = Decimal(text) * SCALE
    if not amount.is_finite() or amount != int(amount) or not 0 <= amount < 2**63:
        raise ValueError("Enter a nonnegative amount with at most seven decimals")
    return int(amount)


def run():
    parser = argparse.ArgumentParser(description="Orbit402 • Stellar Testnet")
    parser.add_argument(
        "--base", default=os.getenv("ORBIT402_URL", "http://127.0.0.1:3082")
    )
    parser.add_argument("--asset", choices=ASSETS, default="XLM")
    sub = parser.add_subparsers(dest="command", required=True)
    call = sub.add_parser("call")
    call.add_argument("url")
    call.add_argument(
        "--max", default="0.003", help="maximum single price in asset units"
    )
    sub.add_parser("status")
    cap = sub.add_parser("budget")
    cap.add_argument(
        "--set",
        metavar="LIMIT",
        help="set daily cap for your Testnet key in asset units",
    )
    args = parser.parse_args()
    base = args.base.rstrip("/")
    if args.command == "status":
        return httpx.get(base + "/status", timeout=10).raise_for_status().json()
    key = agent_key()
    if args.command == "call":
        client = Orbit402(key=key, asset=args.asset, max_amount=units(args.max))
        return client.call(args.url, trace=lambda msg: print(msg, file=sys.stderr))
    if args.set is not None:
        if not key:
            raise PaymentError(
                "Set ORBIT402_KEY_FILE to a private Testnet seed file first"
            )
        print(set_budget(key, args.asset, units(args.set)), file=sys.stderr)
    if key:
        with rpc() as server:
            return {
                "agent": key.public_key,
                "asset": args.asset,
                "budget": budget(server, key.public_key, args.asset),
            }
    return (
        httpx.get(base + "/status", timeout=10)
        .raise_for_status()
        .json()["budgets"][args.asset]
    )


def main():
    try:
        print(json.dumps(run(), indent=2))
    except (
        ValueError,
        ArithmeticError,
        OSError,
        SdkError,
        PaymentError,
        httpx.HTTPError,
    ) as exc:
        sys.exit(f"orbit402: {exc}")


if __name__ == "__main__":
    main()
