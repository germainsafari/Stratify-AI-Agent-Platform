const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api/v1'

export type Framework = 'langgraph' | 'strands'

export interface Definition {
  api_version: string
  kind: string
  metadata: { name: string; version: string; description: string; labels?: Record<string, string> }
  spec: Record<string, unknown>
  content_hash?: string
}

export interface Evidence {
  id: string
  source: string
  fact: string
  citation: { source: string; locator: string }
  confidence: number
  risk_signals: string[]
}

export interface IncidentReport {
  classification: { severity: string; service: string; environment: string; symptoms: string[] }
  evidence: Evidence[]
  likely_root_cause: { summary: string; confidence: number; evidence_ids: string[]; hypothesis: boolean }
  customer_impact: string
  remediation: { risk: string; immediate_actions: string[]; rollback_plan: string[]; verification_checklist: string[] }
  review: { verdict: string; requires_human_approval: boolean; confidence: number; unsupported_claims: string[] }
  assumptions: string[]
  unresolved_questions: string[]
  trace_id: string
  audit_id: string
}

export interface Run {
  run_id: string
  status: string
  framework: Framework
  workflow: string
  input: { service: string; environment: string; description: string }
  result?: IncidentReport
  trace_id: string
  created_at: string
}

export interface RunEvent {
  id: string
  type: string
  sequence: number
  timestamp: string
  status?: string
  message?: string
  node?: string
  outcome?: string
  detail?: string
  approval_id?: string
}

export interface Approval {
  approval_id: string
  run_id: string
  risk: string
  action: string
  status: string
  created_at: string
}

export interface Evaluation {
  evaluation_id: string
  framework: Framework
  cases: number
  passed: number
  pass_rate: number
  results: Array<{ case_id: string; passed: boolean; latency_seconds: number }>
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
  })
  if (!response.ok) {
    const problem = await response.json().catch(() => ({ detail: response.statusText }))
    throw new Error(problem.detail || 'Request failed')
  }
  return response.json() as Promise<T>
}

export const api = {
  health: () => call<{ status: string }>('/health/ready'),
  agents: () => call<Definition[]>('/agents'),
  workflows: () => call<Definition[]>('/workflows'),
  approvals: () => call<Approval[]>('/approvals'),
  run: (id: string) => call<Run>(`/runs/${id}`),
  events: (id: string) => call<RunEvent[]>(`/runs/${id}/events`),
  startRun: (payload: Record<string, unknown>) =>
    call<{ run_id: string; status: string; links: Record<string, string> }>('/runs', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  decide: (id: string, approve: boolean, reason: string) =>
    call<Run>(`/approvals/${id}/decision`, {
      method: 'POST',
      body: JSON.stringify({ approve, reason }),
    }),
  evaluate: (framework: Framework) =>
    call<Evaluation>('/evaluations', {
      method: 'POST',
      body: JSON.stringify({ framework }),
    }),
}

