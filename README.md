# Orbit402 — Stellar x402 Agent Payment Gateway & CLI

**Orbit402** is an HTTP `402 Payment Required` payment gateway, on-chain Soroban registry, CLI client, and live dashboard enabling AI agents and developers to pay for API calls autonomously on the **Stellar** network.

Built for **Stellar Hacks: Full Orbit**.

## How x402 Works on Stellar

1. **Request**: An AI agent or CLI client calls a paid endpoint (e.g. `GET /api/v1/price-feed`).
2. **Challenge (`402 Payment Required`)**: The gateway responds with HTTP `402` and `X-Payment-Required` metadata (amount, asset, recipient, nonce, and Soroban `contract_id`).
3. **On-Chain Settlement**: The client pays via Stellar (or within its on-chain session budget) and obtains a transaction hash / signed receipt.
4. **Proof & Fulfillment (`200 OK`)**: The client retries the request with `X-Payment-Proof`. The gateway verifies the payment against Stellar / Soroban `x402_registry` (with replay protection via `nonce`) and returns the API response.

## Project Structure

```text
stellar-x402-gateway/
├── contracts/
│   └── x402_registry/   # Soroban smart contract: provider registry, agent budgets, receipt verification
├── gateway/             # HTTP 402 Gateway server & payment verification middleware
├── cli/                 # `orbit402` CLI client for developers & AI agents
├── dashboard/           # Live web dashboard & interactive x402 playground
├── tests/               # Integration and E2E tests
├── PLAN.md              # Hackathon development roadmap
└── README.md
```

## Smart Contract (`contracts/x402_registry`)

The `x402_registry` Soroban contract manages:
- **Provider Registry**: Registering paid API providers, pricing, accepted assets, and payout addresses.
- **Agent Session Budgets**: Configuring per-agent spending caps (`daily_limit`) and tracking usage.
- **Receipt Verification & Replay Protection**: Recording and verifying x402 payment receipts keyed by unique `nonce`.

### Run Contract Tests

```bash
cd contracts/x402_registry
cargo test
```
