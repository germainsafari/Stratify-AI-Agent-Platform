# MCP gateway

Three FastMCP services expose observability, deployment and knowledge tools over
streamable HTTP. The internal gateway also provides an in-process deterministic
transport for tests and five-minute local operation. Production registration
must restrict destinations, require authenticated HTTPS/SigV4, cache descriptors
briefly, and retain tool/result hashes rather than sensitive payloads.

