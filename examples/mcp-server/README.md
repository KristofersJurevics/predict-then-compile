# MCP server for Predict-then-Compile

`ptc_mcp_server.py` exposes two MCP tools: `check_action` (typed risk record in, intervention + fired rules + rationale out) and `list_taxonomy`. The packaged server that ships with `predict-then-compile` 2.3.0, `predict-then-compile-mcp`, also has a third tool, `validate_policy`, which lints the text of a policy file. `demo_client.py` starts that packaged server and calls all three tools; its output is in `../run-logs/demo-run.txt`. The server only *decides*; the host enforces. Any decision other than `Proceed`, and any error, means do not proceed.

```bash
pip install "mcp>=2" predict-then-compile==2.3.0
python test_client.py                                # starts the server over stdio and calls it
PTC_POLICY=enterprise-strict-demo python ptc_mcp_server.py   # run it for a host (stdio)
PTC_POLICY=./my-policy.yaml python ptc_mcp_server.py         # your own policy file
```

Tested with `mcp 2.3.0`, `predict-then-compile 2.3.0`, Python 3.13: `test_client.py` lists the tools, calls `check_action` under both bundled policies (Proceed under `illustrative-v1`, Request Human Approval under `enterprise-strict-demo` for the same record), and sends an invalid record (severity 9), which returns `proceed: false` with the error text. Log: `../run-logs/mcp-run.txt`.

Notes: the code uses the mcp 2.x SDK (`from mcp.server.mcpserver import MCPServer`, which replaced `FastMCP`). For mcp 1.x use `from mcp.server.fastmcp import FastMCP`; I did not test 1.x. I tested the stdio transport only, not streamable HTTP, and not a real MCP host application such as an IDE or desktop client.
