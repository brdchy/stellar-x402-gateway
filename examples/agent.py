"""Buy a quote, then request an audit if there is enough budget left."""

import os

from sdk import Orbit402
from sdk.stellar import agent_key

base = os.getenv("ORBIT402_URL", "http://127.0.0.1:3082")
agent = Orbit402(key=agent_key(), max_amount=20_000)
quote = agent.call(base + "/api/v1/price-feed")
print(quote["data"])
receipt = quote["receipt"]
if receipt["daily_limit"] - receipt["spent_today"] >= 20_000:
    print(agent.call(base + "/api/v1/agent-audit")["data"])
