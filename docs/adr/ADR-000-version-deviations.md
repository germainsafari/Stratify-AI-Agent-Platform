# ADR-000: SDK versions and current API deviations

Status: accepted — 2026-07-21

The implementation pins LangGraph 1.2.9, LangChain 1.3.14, Strands Agents
1.48.0, MCP Python SDK 1.28.1 and Bedrock AgentCore 1.18.1.

- LangGraph uses `StateGraph`, `InMemorySaver`, `interrupt` and
  `Command(resume=...)`. LangChain's current `create_agent` supersedes the old
  prebuilt `create_react_agent`; platform workflow code uses explicit graphs.
- Strands uses `Agent`, a deterministic `Model`, `GraphBuilder`, `A2AAgent`,
  `A2AServer`, the current `StrandsA2AExecutor` behind that server, and `@tool`.
  A small authenticated task facade supplements the experimental protocol
  server with explicit idempotency, status, cancellation, and typed artifacts.
- MCP remains on stable 1.x (`FastMCP`, streamable HTTP). Version 2 was still a
  prerelease at selection time and is excluded by the exact pin.
- AgentCore uses `BedrockAgentCoreApp` and the current AgentCore CLI deployment
  lifecycle. AWS integration is optional and never imported in local mode.

These selections were checked against each project's primary documentation.
