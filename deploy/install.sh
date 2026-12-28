#!/usr/bin/env bash
# Run as root from the checkout. The named key must be a dedicated, funded Testnet agent.
set -euo pipefail
cd "$(dirname "$0")/.."
install -d -m 0700 /etc/orbit402
if [ ! -s /etc/orbit402/agent.seed ]; then
  (umask 077; stellar keys secret "${AGENT_ALIAS:-orbit402_agent}" > /etc/orbit402/agent.seed)
fi
/usr/bin/python3 -m venv /opt/orbit402/venv
/opt/orbit402/venv/bin/pip install --upgrade --no-cache-dir '.[gateway]'
install -m 0644 deploy/orbit402.service /etc/systemd/system/orbit402.service
systemctl daemon-reload
systemctl enable orbit402
systemctl restart orbit402
curl --retry 8 --retry-connrefused --retry-delay 1 -fsS http://127.0.0.1:3082/healthz
