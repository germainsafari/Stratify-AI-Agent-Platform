# Enterprise Agent Platform

This repository implements the enterprise agent platform described by the
project specification supplied on 2026-07-21. The executable acceptance
criteria and current status are maintained in `docs/progress.md`; architecture
decisions are recorded in `docs/adr/`.

Core invariants: local operation never requires AWS credentials or paid model
calls, declarative configuration cannot execute code, all tool use is
deny-by-default, every run is tenant scoped and idempotent, and evidence is
required for factual incident conclusions.

