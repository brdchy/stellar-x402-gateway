# Orbit402

**Pay for one API call at a time, with spending limits enforced on Stellar.**

AI agents often need just one data point. Giving an agent a subscription or a general-purpose payment credential makes it hard to control what it buys. Orbit402 lets the agent request a quote over HTTP, pay an approved merchant and receive a verifiable receipt for a single response.

## Try it in under a minute

Open the [live playground](http://129.101.124.169:3082/) and select **Try 402 Flow**. A hosted Testnet agent pays 0.001 XLM for a live XLM/USDC quote. Inspect the five steps, check the budget and follow the transaction link. No wallet setup is required.

[Watch the captioned demo](http://129.101.124.169:3082/demo.mp4) · [MP4 mirror](https://raw.githubusercontent.com/brdchy/stellar-x402-gateway/main/dashboard/Orbit402-demo.mp4) · [Source and quick start](https://github.com/brdchy/stellar-x402-gateway)

## How it works

The FastAPI gateway replies with HTTP 402 and an expiring quote. The Python SDK or CLI signs a Soroban invocation. The registry checks the merchant, exact price, payout address, nonce and daily cap per asset. It transfers funds through a Stellar Asset Contract and records the receipt in the same transaction. The gateway checks the confirmed invocation and receipt via RPC and redeems the proof once. The console follows on-chain events.

## Stellar Testnet evidence

- [Registry](https://stellar.expert/explorer/testnet/contract/CDPMPXTPDGMBL46YEH5H37C3QMQBWCBDWLYUYXMMWNJ2OTVLS7UZL4IK) · [Deployment](https://stellar.expert/explorer/testnet/tx/71730b9d90da0c417154a703a7b1ec07885868dd102040d2cc5e3ecf88047253)
- [Recorded XLM purchase](https://stellar.expert/explorer/testnet/tx/fc1d718b6b1482b58b96ad369cc57ba203bcc16a5cdaed4c97493febf24d83be) · [USDC summary](https://stellar.expert/explorer/testnet/tx/50b7ad2e73df1bf3e7534c9563c1a0ef59b6c0d9e49aa510a7a0fe8e990e5137) · [EURC audit](https://stellar.expert/explorer/testnet/tx/0aa481c17c689f3df0216bafa906c72020f677b6054241058251b6b5f8d35f43)
- A fresh agent spent its [entire daily allowance](https://stellar.expert/explorer/testnet/tx/9709fe9808553320007e14a7cdc85a6b65fd68828460f3fec73e98f1b5cf585c) on [one quote](https://stellar.expert/explorer/testnet/tx/04d6afe26d5d5d653f0f4404b5d7e09b26dff6fe397db5a27d66638f2714bf3b). The gateway rejected replay. Soroban rejected the next purchase in simulation.

The prototype uses Orbit402's own x402-style headers. Network fees are separate from API prices. All settlement uses Testnet funds.
