# ADR-001: Framework-neutral SDK

Domain services depend on internal protocols and Pydantic contracts. LangGraph,
Strands, model providers and runtimes are adapters. This prevents framework
objects from leaking into APIs, persistence and policy decisions.

