# AgentCore runtime adapter

The adapter is optional and excluded from local imports. Install the AWS extra,
configure credentials with the AWS default credential chain, then use the
current AgentCore CLI lifecycle:

```bash
uv sync --extra aws
agentcore configure -e infrastructure/agentcore/entrypoint.py
agentcore dev
agentcore deploy
agentcore invoke '{"service":"checkout-api","environment":"production","description":"Latency rose after deployment"}'
```

Never run `deploy` until the target account, region, role, model access and cost
controls have been reviewed. Use the generated teardown command after a test.

