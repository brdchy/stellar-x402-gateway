# Orbit402

**An AI agent buys one API response at a time. A Soroban contract enforces its daily budget.**

[Open the Stellar Testnet playground](http://129.101.124.169:3082/) · [Watch the 47-second demo](http://129.101.124.169:3082/demo.mp4) · [Download MP4](https://raw.githubusercontent.com/brdchy/stellar-x402-gateway/main/dashboard/Orbit402-demo.mp4) · [Explore the contract](https://stellar.expert/explorer/testnet/contract/CDPMPXTPDGMBL46YEH5H37C3QMQBWCBDWLYUYXMMWNJ2OTVLS7UZL4IK)

Built for **Stellar Hacks: Full Orbit**. Select **Price feed** and click **Try 402 Flow**. The hosted Testnet wallet spends 0.001 XLM to fetch a live XLM/USDC quote. Click any completed step to inspect its data. Open the transaction link to verify settlement independently.

![Orbit402 payment playground, daily limits and verified Testnet receipts](docs/dashboard.png)

## Testnet evidence

| Resource | Value |
| --- | --- |
| Contract ID | [`CDPMPXTPDGMBL46YEH5H37C3QMQBWCBDWLYUYXMMWNJ2OTVLS7UZL4IK`](https://stellar.expert/explorer/testnet/contract/CDPMPXTPDGMBL46YEH5H37C3QMQBWCBDWLYUYXMMWNJ2OTVLS7UZL4IK) |
| Administrator and merchant | [`GB5FVT6B2S6UTIVKL5HCYEU4SU5OBCSCN5BYQFJIEXME6HNSLCYH3QUI`](https://stellar.expert/explorer/testnet/account/GB5FVT6B2S6UTIVKL5HCYEU4SU5OBCSCN5BYQFJIEXME6HNSLCYH3QUI) |
| WASM | 10,136 bytes · SHA-256 `64100dc173a3fa43256391ff75102a22654efa4be475ce7cc14f765d56bf09d9` |
| Deployment | [WASM upload](https://stellar.expert/explorer/testnet/tx/3a0444b92de537de6fc2f25d133a3a4cc9e5760222bc72308e01247881cf2a7b) · [Deploy at ledger 6,494,961](https://stellar.expert/explorer/testnet/tx/71730b9d90da0c417154a703a7b1ec07885868dd102040d2cc5e3ecf88047253) |
| Configuration | [Allow merchant](https://stellar.expert/explorer/testnet/tx/80876cd1bde0656d5464d0c8d25880e78f6976df1e135c55db212054a278940e) · [Register price feed](https://stellar.expert/explorer/testnet/tx/3440334992520beb4c50851aaf8982645b65a84d251297035d8394f6b754a2b5) · [Set agent cap](https://stellar.expert/explorer/testnet/tx/fef088348641efb0fac735185398c51596b9546481ecc6871582594f3b25c472) |
| Settled calls | [XLM in the video](https://stellar.expert/explorer/testnet/tx/fc1d718b6b1482b58b96ad369cc57ba203bcc16a5cdaed4c97493febf24d83be) · [USDC summary](https://stellar.expert/explorer/testnet/tx/50b7ad2e73df1bf3e7534c9563c1a0ef59b6c0d9e49aa510a7a0fe8e990e5137) · [EURC audit](https://stellar.expert/explorer/testnet/tx/0aa481c17c689f3df0216bafa906c72020f677b6054241058251b6b5f8d35f43) |

[deployment.json](deployment.json) contains the network passphrase, RPC endpoint, account addresses, asset contract IDs and all 27 transaction hashes. Run `python deploy/verify.py` to check the WASM, registered routes, transaction statuses and stored receipts while RPC history is available. The [USDC](https://developers.circle.com/stablecoins/usdc-contract-addresses) and [EURC](https://developers.circle.com/stablecoins/eurc-contract-addresses) issuer addresses are Circle's Stellar Testnet entries.

## Quick start

Python 3.11+ with venv is sufficient for the gateway and client. Run from the repository root.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[gateway,test]'
uvicorn gateway.app:app --host 127.0.0.1 --port 3082
```

Open [localhost:3082](http://127.0.0.1:3082). The default mode is offline. It simulates settlement in SQLite and labels the quote as a fixture. In a second terminal run the following commands.

```bash
source .venv/bin/activate
orbit402 status
orbit402 budget
orbit402 call http://127.0.0.1:3082/api/v1/price-feed
orbit402 --asset EURC call http://127.0.0.1:3082/api/v1/agent-audit
python examples/agent.py
```

### Buy with your own Testnet key

Start the local gateway with `ORBIT402_MODE=testnet uvicorn gateway.app:app --port 3082`. Wait for the first ledger sync. Create a disposable agent using Stellar CLI in the client terminal.

```bash
stellar keys generate my_orbit_agent --network testnet --fund
export ORBIT402_SECRET="$(stellar keys secret my_orbit_agent)"
orbit402 budget --set 0.01
orbit402 call http://127.0.0.1:3082/api/v1/price-feed --max 0.001
orbit402 budget
unset ORBIT402_SECRET
```

The client signs locally. Alternatively, point `ORBIT402_KEY_FILE` at a private, single-line Testnet seed file. Without a local key, the client uses the gateway's playground wallet when enabled. The public wallet sponsors only XLM. An agent paying with USDC or EURC needs its own trustline, balance, matching asset budget and XLM for network fees.

```python
from sdk import Orbit402
from sdk.stellar import agent_key

agent = Orbit402(key=agent_key(), max_amount=10_000)
answer = agent.call("http://127.0.0.1:3082/api/v1/price-feed")
print(answer["data"], answer["receipt"]["tx_hash"])
```

The SDK uses integer subunits. CLI flags `--max` and `budget --set` use whole asset units with up to seven decimals. The contract accounts for API charges separately from Stellar network fees. A client-side fee ceiling of 0.05 XLM applies to each signed transaction. Testnet resource fees can exceed the API price.

## Architecture and HTTP flow

```mermaid
sequenceDiagram
    participant A as Agent / CLI / browser
    participant G as FastAPI gateway
    participant R as Soroban registry
    participant T as Stellar Asset Contract
    A->>G: GET /api/v1/price-feed
    G-->>A: 402 + X-Payment-Required
    A->>R: Signed record_receipt with exact quote
    R->>R: Authorize agent, check merchant, nonce, price and budget
    R->>T: Transfer agent funds to payout address
    R-->>A: Receipt and Paid event in successful transaction
    A->>G: Same GET + X-Payment-Proof
    G->>R: Read confirmed transaction via Stellar RPC
    G->>G: Match envelope and receipt, consume nonce atomically
    G-->>A: 200 + data and receipt
```

Orbit402 implements a custom x402-style HTTP exchange. Use the included SDK for this header format. The browser delegates signing to a restricted Testnet wallet through `POST /playground/pay`. Agents with a local key submit directly to Soroban.

| Paid GET | Price in XLM, USDC or EURC | Result |
| --- | ---: | --- |
| `/api/v1/price-feed` | 0.001 | Public Stellar DEX bid and ask, with observation time |
| `/api/v1/summarize?text=...` | 0.003 | Extractive sentence summary |
| `/api/v1/agent-audit` | 0.002 | Paying agent's remaining allowance and next UTC reset |
| `/api/v1/health` | 0.0005 | Settlement ledger, contract and network |

`GET /healthz` is free for service checks. `GET /status` exposes the configured routes, public agent budgets, sync time and latest 50 receipts. The indexer follows Soroban events and checks transactions independently, including direct CLI calls. On startup it looks back up to 17,280 ledgers and retains indexed receipts on disk.

### Wire format

1. Set `X-Asset` to `XLM` (default), `USDC` or `EURC`. The JSON in `X-Payment-Required` includes `amount`, `asset`, `asset_id`, `recipient`, `nonce`, `token`, `provider_id`, `contract_id`, `network` and `expires_at` (Unix seconds). One whole asset equals 10,000,000 subunits.
2. Keep the token private. The contract receives only the public quote fields. The SDK pins the merchant, route, price, asset contract, registry and Testnet passphrase.
3. Before the 180-second expiry, retry the same route and query with the same asset and JSON `X-Payment-Proof` containing `nonce`, `token` and `tx_hash`. Invalid credentials or a mismatched payment return `401`, replay returns `409` and an expired quote returns `402`. An unavailable verifier fails closed with `503`.
4. A fresh quote beyond the cap fails Soroban simulation with contract error 7. A duplicate on-chain nonce fails with error 8. The gateway also checks its durable redemption state. If confirmation is uncertain, check the hash before buying again.

### Trust boundaries

- [Registry](contracts/x402_registry/src/lib.rs) uses a constructor for the administrator. Merchant and payout pairs must be approved at registration and settlement. Transfers, spending counters and receipts commit atomically.
- Each agent has a mandatory cap per asset. A separate budget owner and agent jointly authorize initial enrollment. Only that owner can update the cap. A zero cap freezes spending. The CLI's simple setup uses a self-managed agent.
- [Gateway](gateway/) accepts successful single-operation direct calls from the paying account. It checks the signed invocation and returned receipt. SQLite stores a hash of the private token and binds the quote to the request. The transaction hash alone cannot redeem a response.
- The [public HTTP demo](http://129.101.124.169:3082/) is for disposable Testnet data. Keep sensitive input off this host. Use HTTPS for a private deployment. Keys stay outside Git. Testnet resets and RPC history retention can invalidate old evidence.

## Reproduce the checks

```bash
cargo test --locked -j 1
cargo clippy --locked -j 1 --all-targets -- -D warnings
rustup target add wasm32v1-none
CARGO_BUILD_JOBS=1 stellar contract build
python -m pytest -q
ruff check .
python deploy/verify.py
```

The offline suite covers concurrent redemption, budget races, expiry, altered quotes and restart persistence. The following opt-in tests make real Testnet payments. The first creates a new in-memory Friendbot account and checks `402 → 401 → 200 → 409`, duplicate settlement and budget exhaustion. The second runs desktop and mobile flows in Chrome.

```bash
ORBIT402_E2E=http://127.0.0.1:3082 python -m pytest -q
python -m pip install playwright
python tests/browser.py http://129.101.124.169:3082/
```

### Deploy and operate

Built with Stellar CLI 30.0.1 and soroban-sdk 30.0.0. To deploy a fresh instance after the WASM build, run the following from the root.

```bash
stellar keys generate my_orbit_admin --network testnet --fund
ADMIN=$(stellar keys address my_orbit_admin)
ID=$(stellar contract deploy --network testnet --source-account my_orbit_admin \
  --wasm target/wasm32v1-none/release/x402_registry.wasm -- --admin "$ADMIN")
SAC=$(python -c 'from sdk.stellar import ASSETS; print(ASSETS["XLM"])')
stellar contract invoke --id "$ID" --network testnet --source-account my_orbit_admin -- \
  set_merchant --merchant "$ADMIN" --payout "$ADMIN" --allowed
stellar contract invoke --id "$ID" --network testnet --source-account my_orbit_admin -- \
  register_provider --owner "$ADMIN" --payout "$ADMIN" --provider_id /api/v1/price-feed \
  --price 10000 --asset "$SAC"
```

Repeat registration per route and asset. Update the pinned [manifest](deployment.json) for the new instance before installing the gateway and clients. The deployed service runs one Uvicorn worker on **3082**. [deploy/install.sh](deploy/install.sh) installs the package, loads the dedicated agent key through systemd credentials and enables [orbit402.service](deploy/orbit402.service) under a dynamic user. Run it as root on a systemd host with a funded `AGENT_ALIAS` and a configured XLM cap. Persistent state lives in `/var/lib/orbit402`. Inspect with `systemctl status orbit402` and `journalctl -u orbit402`.

The [dashboard](dashboard/) uses locally bundled Geist and Geist Mono fonts under their included OFL licenses. Its orbital illustration is drawn in Canvas. See the [submission text](DORAHACKS_SUBMISSION.md) and [project plan](PLAN.md).
