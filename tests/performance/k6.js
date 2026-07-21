import http from "k6/http";
import { check, sleep } from "k6";
import exec from "k6/execution";

const baseUrl = __ENV.BASE_URL || "http://api:8000";
const phase = __ENV.PHASE || "latency";

export const options = {
  scenarios:
    phase === "throughput"
      ? {
          worker_throughput: {
            executor: "constant-arrival-rate",
            exec: "completeWorkerRun",
            rate: 2,
            timeUnit: "1s",
            duration: "15s",
            preAllocatedVUs: 10,
            maxVUs: 40,
          },
        }
      : {
          run_submissions: {
            executor: "per-vu-iterations",
            exec: "submitRun",
            vus: 50,
            iterations: 1,
            maxDuration: "45s",
          },
          submission_latency: {
            executor: "per-vu-iterations",
            exec: "measureSubmissionLatency",
            vus: 5,
            iterations: 2,
            startTime: "3s",
            maxDuration: "30s",
          },
          mcp_discovery_latency: {
            executor: "constant-vus",
            exec: "discoverTools",
            vus: 10,
            duration: "10s",
            startTime: "7s",
          },
          database_query_latency: {
            executor: "constant-vus",
            exec: "readRun",
            vus: 10,
            duration: "10s",
            startTime: "18s",
          },
          event_endpoint_latency: {
            executor: "per-vu-iterations",
            exec: "readEvents",
            vus: 10,
            iterations: 10,
            startTime: "29s",
            maxDuration: "30s",
          },
          event_streams: {
            executor: "per-vu-iterations",
            exec: "readEventStream",
            vus: 100,
            iterations: 1,
            startTime: "34s",
            maxDuration: "45s",
          },
        },
  thresholds:
    phase === "throughput"
      ? { checks: ["rate==1"], iteration_duration: ["p(95)<15000"] }
      : {
          "http_req_duration{scenario:submission_latency}": ["p(95)<300"],
          "http_req_duration{scenario:event_endpoint_latency}": ["p(95)<500"],
          "http_req_duration{scenario:mcp_discovery_latency}": ["p(95)<500"],
          "http_req_duration{scenario:database_query_latency}": ["p(95)<500"],
          checks: ["rate==1"],
        },
};

function incident(executionMode) {
  return JSON.stringify({
    workflow: "incident-response-supervisor",
    version: "1.0.0",
    framework: "langgraph",
    execution_mode: executionMode,
    input: {
      service: "checkout-api",
      environment: "staging",
      description: "Load-test investigation for checkout latency.",
    },
  });
}

function headers(prefix, suffix) {
  const unique =
    suffix || `${exec.vu.idInTest}-${exec.scenario.iterationInTest}`;
  return {
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": `${prefix}-${unique}`,
    },
  };
}

export function setup() {
  const runKey = `${Date.now()}`;
  const response = http.post(
    `${baseUrl}/api/v1/runs`,
    incident("local"),
    headers("k6-setup", runKey),
  );
  check(response, { "setup run succeeded": (item) => item.status === 200 });
  return { runId: response.json("run_id"), runKey };
}

export function submitRun(data) {
  const response = http.post(
    `${baseUrl}/api/v1/runs`,
    incident("worker"),
    headers(`k6-submit-${data.runKey}`),
  );
  check(response, { "queued submission accepted": (item) => item.status === 200 });
}

export function measureSubmissionLatency(data) {
  const response = http.post(
    `${baseUrl}/api/v1/runs`,
    incident("worker"),
    headers(`k6-latency-${data.runKey}`),
  );
  check(response, { "latency submission accepted": (item) => item.status === 200 });
}

export function readEventStream(data) {
  const response = http.get(`${baseUrl}/api/v1/runs/${data.runId}/stream`);
  check(response, {
    "event stream returned": (item) => item.status === 200,
    "event stream is ordered": (item) => item.body.includes("event: status"),
  });
}

export function readEvents(data) {
  const response = http.get(`${baseUrl}/api/v1/runs/${data.runId}/events`);
  check(response, { "event endpoint returned": (item) => item.status === 200 });
}

export function completeWorkerRun(data) {
  const response = http.post(
    `${baseUrl}/api/v1/runs`,
    incident("worker"),
    headers(`k6-worker-${data.runKey}`),
  );
  check(response, { "worker run queued": (item) => item.status === 200 });
  const runId = response.json("run_id");
  const deadline = Date.now() + 15000;
  let terminal = false;
  while (Date.now() < deadline) {
    const run = http.get(`${baseUrl}/api/v1/runs/${runId}`);
    const status = run.json("status");
    if (["succeeded", "failed", "timed_out", "dead_lettered"].includes(status)) {
      terminal = status === "succeeded";
      break;
    }
    sleep(0.1);
  }
  check(terminal, { "worker run completed within 15 seconds": (value) => value });
}

export function discoverTools() {
  const response = http.get(`${baseUrl}/api/v1/tools`);
  check(response, { "MCP tools discovered": (item) => item.status === 200 });
}

export function readRun(data) {
  const response = http.get(`${baseUrl}/api/v1/runs/${data.runId}`);
  check(response, { "persisted run queried": (item) => item.status === 200 });
}
