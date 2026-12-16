# LangChain / LangGraph middleware for Predict-then-Compile

`ptc_middleware.py` provides `make_guard(policy)`, an agent middleware built with `@wrap_tool_call` (LangChain 1.x `create_agent`, which runs on LangGraph). Before each tool executes it computes a typed risk record, compiles it under the YAML policy, and runs the tool only on `Proceed`. Otherwise the model receives an error `ToolMessage` naming the policy, the intervention and the rationale. Errors (unknown tool, invalid record) block.

```bash
pip install langchain langgraph predict-then-compile==2.3.0
python run_demo.py
PTC_POLICY=enterprise-strict-demo python run_demo.py
```

A run (`langchain 1.5.3`, `langgraph 1.3.1`, `predict-then-compile 2.3.0`, scripted fake chat model, no API key): of three proposed tool calls, only `search_docs` executed; `send_payment` was blocked (Request Human Approval) and `export_customer_list` was blocked (Abstain / Block), under both bundled policies. Log: `../run-logs/langgraph-run.txt`.

Limits: the fake model and the toy risk lookup stand in for a real model and a real perception head. Not tested with a real LLM, async invocation (`awrap_tool_call`), or LangGraph's `ToolNode` outside `create_agent`. Consider LangChain's built-in human-in-the-loop middleware for routing `Request Human Approval` to a person.
