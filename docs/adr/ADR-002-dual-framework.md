# ADR-002: Dual framework strategy

Both framework adapters execute the same typed incident contract and normalize
events and reports. Deterministic local logic is shared; framework-native graph
construction is isolated and can be selected per request.

