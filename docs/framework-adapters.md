# Framework adapters

LangGraph 1.2.9 uses `StateGraph`, explicit typed state, parallel graph edges,
an all-branch join, `InMemorySaver`, `interrupt`, and `Command(resume=...)`.
Strands 1.48.0 uses current `Agent`, `Model`, `@tool`, and `GraphBuilder` APIs in
a bounded six-node DAG. Review is delegated through the A2A gateway when a
remote endpoint is configured. Framework-specific messages and events never
cross the adapter.
