# Stuck run

Inspect the last durable event, checkpoint, worker lease and deadline. Do not
delete the run. Cancel through the API or allow lease recovery; resume an
approval exactly once. Dead-letter the run for manual inspection after bounded
retries.

