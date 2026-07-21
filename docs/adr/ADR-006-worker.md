# ADR-006: Local worker

A small Redis lease queue provides claim, heartbeat, retry and dead-letter
semantics without Celery. The interface is replaceable by SQS or Step Functions.

