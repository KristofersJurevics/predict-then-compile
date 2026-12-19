"""End-to-end check: start the installed console script over stdio and call every tool."""
import asyncio, json, os, shutil
from mcp import Client
from mcp.client.stdio import StdioServerParameters

REC = dict(risk_severity=5, risk_domains=["Financial / Assets"], risk_drivers=["Risky Requested Outcome"])

async def main():
    cmd = shutil.which("predict-then-compile-mcp")
    for pol in ("illustrative-v1", "enterprise-strict-demo"):
        params = StdioServerParameters(command=cmd, args=[], env={**os.environ, "PTC_POLICY": pol})
        async with Client(params) as c:
            print(pol, "tools:", [t.name for t in (await c.list_tools()).tools])
            print(pol, "check_action ->", json.dumps(json.loads((await c.call_tool("check_action", REC)).content[0].text))[:300])
            print(pol, "severity 9 ->", (await c.call_tool("check_action", {**REC, "risk_severity": 9})).content[0].text[:200])
            print(pol, "validate_policy(bad) ->", (await c.call_tool("validate_policy", {"policy_yaml": "policy_id: x\npriorty: [Proceed]\nrules: []\n"})).content[0].text[:300])
asyncio.run(main())
