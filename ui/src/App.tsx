import {
  Activity,
  AlertTriangle,
  ArrowRight,
  BadgeCheck,
  Blocks,
  Bot,
  Check,
  ChevronRight,
  CircleDot,
  ClipboardCheck,
  FileSearch,
  Gauge,
  GitBranch,
  HeartPulse,
  LayoutDashboard,
  ListChecks,
  Play,
  RefreshCw,
  Route,
  ScrollText,
  ShieldCheck,
  Sparkles,
  TerminalSquare,
  TimerReset,
  Wrench,
  X,
} from 'lucide-react'
import { FormEvent, ReactNode, type CSSProperties, useCallback, useEffect, useState } from 'react'
import { api, Approval, Definition, Evaluation, Framework, Run, RunEvent } from './api'

type View = 'overview' | 'agents' | 'workflows' | 'new-run' | 'run' | 'spans' | 'approvals' | 'evaluations' | 'health'

const nav: Array<{ id: View; label: string; icon: typeof Gauge }> = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'agents', label: 'Agents', icon: Bot },
  { id: 'workflows', label: 'Workflows', icon: GitBranch },
  { id: 'new-run', label: 'New incident', icon: Play },
  { id: 'run', label: 'Run details', icon: ScrollText },
  { id: 'spans', label: 'Agent & tool spans', icon: Route },
  { id: 'approvals', label: 'Approvals', icon: ShieldCheck },
  { id: 'evaluations', label: 'Evaluations', icon: ClipboardCheck },
  { id: 'health', label: 'Platform health', icon: HeartPulse },
]

function formatName(value: string) {
  return value.replaceAll('-', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function Pill({ children, tone = 'neutral' }: { children: ReactNode; tone?: string }) {
  return <span className={`pill ${tone}`}>{children}</span>
}

function Empty({ icon: Icon, title, detail }: { icon: typeof Gauge; title: string; detail: string }) {
  return (
    <div className="empty-state">
      <Icon size={24} />
      <strong>{title}</strong>
      <span>{detail}</span>
    </div>
  )
}

export default function App() {
  const [view, setView] = useState<View>('overview')
  const [agents, setAgents] = useState<Definition[]>([])
  const [workflows, setWorkflows] = useState<Definition[]>([])
  const [approvals, setApprovals] = useState<Approval[]>([])
  const [health, setHealth] = useState<'checking' | 'ready' | 'offline'>('checking')
  const [run, setRun] = useState<Run | null>(null)
  const [events, setEvents] = useState<RunEvent[]>([])
  const [evaluations, setEvaluations] = useState<Evaluation[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const refresh = useCallback(async () => {
    try {
      const [nextHealth, nextAgents, nextWorkflows, nextApprovals] = await Promise.all([
        api.health(),
        api.agents(),
        api.workflows(),
        api.approvals(),
      ])
      setHealth(nextHealth.status === 'ready' ? 'ready' : 'offline')
      setAgents(nextAgents)
      setWorkflows(nextWorkflows)
      setApprovals(nextApprovals)
      setError('')
    } catch (caught) {
      setHealth('offline')
      setError(caught instanceof Error ? caught.message : 'Unable to reach the platform')
    }
  }, [])

  const refreshRun = useCallback(async (id: string) => {
    const [nextRun, nextEvents] = await Promise.all([api.run(id), api.events(id)])
    setRun(nextRun)
    setEvents(nextEvents)
    return nextRun
  }, [])

  useEffect(() => {
    const timer = window.setTimeout(() => void refresh(), 0)
    return () => window.clearTimeout(timer)
  }, [refresh])

  async function startIncident(input: { service: string; environment: string; description: string; framework: Framework }) {
    setLoading(true)
    setError('')
    try {
      const created = await api.startRun({
        workflow: 'incident-response-supervisor',
        version: '1.0.0',
        framework: input.framework,
        execution_mode: 'local',
        input: { service: input.service, environment: input.environment, description: input.description },
        idempotency_key: `ui-${Date.now()}`,
      })
      await refreshRun(created.run_id)
      await refresh()
      setView('run')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Run submission failed')
    } finally {
      setLoading(false)
    }
  }

  async function decide(approval: Approval, approve: boolean) {
    setLoading(true)
    try {
      const updated = await api.decide(approval.approval_id, approve, approve ? 'Approved after evidence review' : 'Rejected pending safer plan')
      setRun(updated)
      await refreshRun(updated.run_id)
      await refresh()
      setView('run')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Decision failed')
    } finally {
      setLoading(false)
    }
  }

  async function evaluate(framework: Framework) {
    setLoading(true)
    try {
      const result = await api.evaluate(framework)
      setEvaluations((current) => [result, ...current.filter((item) => item.framework !== framework)])
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Evaluation failed')
    } finally {
      setLoading(false)
    }
  }

  const pending = approvals.filter((item) => item.status === 'pending')
  const activeLabel = nav.find((item) => item.id === view)?.label || 'Overview'

  return (
    <div className="shell">
      <aside className="sidebar">
        <button className="brand" onClick={() => setView('overview')} aria-label="Open overview">
          <span className="brand-mark"><Sparkles size={18} /></span>
          <span><strong>Stratify</strong><small>Agent operations</small></span>
        </button>
        <nav aria-label="Platform navigation">
          {nav.map(({ id, label, icon: Icon }) => (
            <button key={id} className={view === id ? 'active' : ''} onClick={() => setView(id)}>
              <Icon size={17} /><span>{label}</span>
              {id === 'approvals' && pending.length > 0 ? <b>{pending.length}</b> : null}
            </button>
          ))}
        </nav>
        <div className="sidebar-footer">
          <span className={`status-dot ${health}`} />
          <span><strong>{health === 'ready' ? 'All systems ready' : health === 'checking' ? 'Checking platform' : 'Platform unavailable'}</strong><small>Local environment</small></span>
        </div>
      </aside>

      <main>
        <header className="topbar">
          <div><span>Operations</span><ChevronRight size={14} /><strong>{activeLabel}</strong></div>
          <div className="top-actions">
            <a href="/docs" target="_blank" rel="noreferrer"><TerminalSquare size={16} /> API docs</a>
            <button className="icon-button" onClick={() => void refresh()} aria-label="Refresh data"><RefreshCw size={16} /></button>
            <div className="avatar">GS</div>
          </div>
        </header>

        <div className="page">
          {error ? <div className="error-banner"><AlertTriangle size={17} />{error}<button onClick={() => setError('')}><X size={15} /></button></div> : null}
          {view === 'overview' && <Overview agents={agents} workflows={workflows} pending={pending.length} health={health} run={run} go={setView} />}
          {view === 'agents' && <Agents definitions={agents} />}
          {view === 'workflows' && <Workflows definitions={workflows} />}
          {view === 'new-run' && <NewIncident onSubmit={startIncident} loading={loading} />}
          {view === 'run' && <RunDetails run={run} events={events} onRefresh={() => run && void refreshRun(run.run_id)} go={setView} />}
          {view === 'spans' && <Spans run={run} events={events} />}
          {view === 'approvals' && <Approvals items={approvals} onDecide={decide} loading={loading} />}
          {view === 'evaluations' && <Evaluations results={evaluations} onRun={evaluate} loading={loading} />}
          {view === 'health' && <Health status={health} />}
        </div>
      </main>
    </div>
  )
}

function PageTitle({ eyebrow, title, detail, action }: { eyebrow: string; title: string; detail: string; action?: ReactNode }) {
  return <div className="page-title"><div><span>{eyebrow}</span><h1>{title}</h1><p>{detail}</p></div>{action}</div>
}

function Overview({ agents, workflows, pending, health, run, go }: { agents: Definition[]; workflows: Definition[]; pending: number; health: string; run: Run | null; go: (view: View) => void }) {
  return <>
    <PageTitle eyebrow="Command center" title="Evidence before action." detail="One place to run, inspect, govern, and compare your enterprise agents." action={<button className="primary" onClick={() => go('new-run')}><Play size={16} /> Investigate incident</button>} />
    <section className="metric-grid">
      <article><Bot /><span>Published agents</span><strong>{agents.length}</strong><small>Across both frameworks</small></article>
      <article><GitBranch /><span>Workflow versions</span><strong>{workflows.length}</strong><small>Immutable definitions</small></article>
      <article><TimerReset /><span>Pending approvals</span><strong>{pending}</strong><small>{pending ? 'Human decision required' : 'No blocked runs'}</small></article>
      <article><HeartPulse /><span>Platform health</span><strong className={health}>{health}</strong><small>API and persistence</small></article>
    </section>
    <section className="overview-grid">
      <article className="panel workflow-preview">
        <div className="panel-head"><div><span>Primary workflow</span><h2>Incident response supervisor</h2></div><Pill tone="green">Production shaped</Pill></div>
        <div className="mini-flow"><div>Triage</div><ArrowRight /><div className="stack"><span>Metrics</span><span>Deployments</span><span>Knowledge</span></div><ArrowRight /><div>Synthesize</div><ArrowRight /><div>Review</div></div>
        <div className="panel-foot"><span><Blocks size={15} /> Parallel evidence join</span><span><ShieldCheck size={15} /> Policy-bound approval</span><button onClick={() => go('workflows')}>Inspect workflow <ArrowRight size={14} /></button></div>
      </article>
      <article className="panel last-run">
        <div className="panel-head"><div><span>Latest local run</span><h2>{run ? run.input.service : 'No run yet'}</h2></div>{run ? <Pill tone={run.status === 'succeeded' ? 'green' : 'amber'}>{run.status}</Pill> : null}</div>
        {run ? <><p>{run.input.description}</p><dl><div><dt>Framework</dt><dd>{formatName(run.framework)}</dd></div><div><dt>Trace</dt><dd>{run.trace_id.slice(0, 12)}…</dd></div></dl><button className="text-button" onClick={() => go('run')}>Open investigation <ArrowRight size={14} /></button></> : <Empty icon={FileSearch} title="Start with a real incident" detail="The seeded checkout regression is ready to investigate." />}
      </article>
    </section>
  </>
}

function Agents({ definitions }: { definitions: Definition[] }) {
  return <><PageTitle eyebrow="Registry" title="Specialists with boundaries." detail="Each agent is versioned, allowlisted, budgeted, and observable by default." />
    {definitions.length ? <div className="card-grid">{definitions.map((item) => {
      const spec = item.spec as { framework?: string; pattern?: string; tools?: { allow?: string[] }; policies?: string[] }
      return <article className="definition-card" key={`${item.metadata.name}-${item.metadata.version}`}><div className="definition-icon"><Bot size={20} /></div><div className="definition-main"><div><h2>{formatName(item.metadata.name)}</h2><Pill>{item.metadata.version}</Pill></div><p>{item.metadata.description}</p><div className="tag-row"><Pill tone="green">{spec.framework || 'internal'}</Pill><Pill>{spec.pattern || 'agent'}</Pill><Pill>{spec.tools?.allow?.length || 0} tools</Pill></div></div><footer><span><ShieldCheck size={14} />{spec.policies?.length || 0} policies</span><span><CircleDot size={14} />Immutable</span></footer></article>
    })}</div> : <Empty icon={Bot} title="Registry is ready" detail="Run the seed command to publish the six incident specialists." />}
  </>
}

function Workflows({ definitions }: { definitions: Definition[] }) {
  return <><PageTitle eyebrow="Orchestration" title="The investigation, made inspectable." detail="A typed graph fans out for evidence, rejoins for synthesis, and pauses before risky action." />
    <article className="panel graph-panel">
      <div className="graph-lane"><GraphNode icon={FileSearch} label="Triage" detail="Scope & severity" /><Connector /><div className="parallel-nodes"><GraphNode icon={Activity} label="Observability" detail="Metrics & logs" /><GraphNode icon={GitBranch} label="Deployments" detail="History & diffs" /><GraphNode icon={ScrollText} label="Knowledge" detail="Runbooks" /></div><Connector /><GraphNode icon={Sparkles} label="Synthesize" detail="Evidence join" /><Connector /><GraphNode icon={ShieldCheck} label="Review" detail="Claims & policy" /><Connector /><GraphNode icon={BadgeCheck} label="Approval" detail="Human gate" /></div>
    </article>
    <div className="workflow-list">{definitions.map((item) => <article key={item.metadata.name}><div><GitBranch size={18} /><span><strong>{formatName(item.metadata.name)}</strong><small>{item.metadata.description}</small></span></div><Pill tone="green">{String((item.spec as { framework?: string }).framework)}</Pill><Pill>{item.metadata.version}</Pill></article>)}</div>
  </>
}

function GraphNode({ icon: Icon, label, detail }: { icon: typeof Gauge; label: string; detail: string }) {
  return <div className="graph-node"><Icon size={19} /><strong>{label}</strong><small>{detail}</small></div>
}
function Connector() { return <div className="connector"><span /></div> }

function NewIncident({ onSubmit, loading }: { onSubmit: (input: { service: string; environment: string; description: string; framework: Framework }) => Promise<void>; loading: boolean }) {
  const [service, setService] = useState('checkout-api')
  const [environment, setEnvironment] = useState('production')
  const [framework, setFramework] = useState<Framework>('langgraph')
  const [description, setDescription] = useState('Checkout API latency rose above 2 seconds after deployment dep-2026-07-20-17. Identify the likely cause, assess customer impact, and propose a safe remediation plan.')
  function submit(event: FormEvent) { event.preventDefault(); void onSubmit({ service, environment, framework, description }) }
  return <><PageTitle eyebrow="New investigation" title="Give the supervisor a signal." detail="Agents will discover evidence through governed tools. The incident text never contains the answer." />
    <form className="incident-form" onSubmit={submit}>
      <div className="form-section"><span>01 · Scope</span><div className="form-grid"><label>Service<input value={service} onChange={(e) => setService(e.target.value)} required /></label><label>Environment<select value={environment} onChange={(e) => setEnvironment(e.target.value)}><option>production</option><option>staging</option><option>development</option></select></label></div></div>
      <div className="form-section"><span>02 · Framework</span><div className="framework-picker"><button type="button" className={framework === 'langgraph' ? 'selected' : ''} onClick={() => setFramework('langgraph')}><GitBranch /><span><strong>LangGraph</strong><small>StateGraph + checkpoint interrupt</small></span><Check /></button><button type="button" className={framework === 'strands' ? 'selected' : ''} onClick={() => setFramework('strands')}><Sparkles /><span><strong>Strands</strong><small>Normalized graph + A2A review</small></span><Check /></button></div></div>
      <div className="form-section"><span>03 · Incident signal</span><label>Description<textarea rows={7} value={description} onChange={(e) => setDescription(e.target.value)} required minLength={3} /><small>{description.length} / 4000</small></label></div>
      <footer><div><ShieldCheck size={18} /><span><strong>Bounded execution</strong><small>30 steps · 20 tool calls · 5 minute deadline</small></span></div><button className="primary" disabled={loading}>{loading ? <RefreshCw className="spin" size={17} /> : <Play size={17} />} Start investigation</button></footer>
    </form>
  </>
}

function RunDetails({ run, events, onRefresh, go }: { run: Run | null; events: RunEvent[]; onRefresh: () => void; go: (view: View) => void }) {
  if (!run) return <><PageTitle eyebrow="Run details" title="No investigation selected." detail="Start an incident to see live events, evidence, review, and remediation." /><Empty icon={ScrollText} title="Nothing to inspect yet" detail="Your latest run will remain available here." /></>
  const report = run.result
  return <><PageTitle eyebrow={`Run ${run.run_id.slice(0, 8)}`} title={run.input.service} detail={run.input.description} action={<div className="title-actions"><Pill tone={run.status === 'succeeded' ? 'green' : run.status.includes('approval') ? 'amber' : 'neutral'}>{run.status}</Pill><button className="icon-button" onClick={onRefresh}><RefreshCw size={16} /></button></div>} />
    <div className="run-meta"><span><GitBranch />{formatName(run.framework)}</span><span><Route />Trace {run.trace_id.slice(0, 12)}…</span><span><CircleDot />{new Date(run.created_at).toLocaleString()}</span></div>
    <div className="run-layout"><div className="run-report">
      {report ? <>
        <section className="report-section classification"><div className="report-icon"><AlertTriangle /></div><div><span>Incident classification</span><h2>{report.classification.severity} · {report.classification.environment}</h2><div className="tag-row">{report.classification.symptoms.map((item) => <Pill key={item}>{item}</Pill>)}</div></div></section>
        <section className="report-section"><span>Likely root cause</span><div className="confidence"><strong>{Math.round(report.likely_root_cause.confidence * 100)}%</strong><i><b style={{ width: `${report.likely_root_cause.confidence * 100}%` }} /></i><small>confidence</small></div><h2>{report.likely_root_cause.summary}</h2><p>{report.customer_impact}</p></section>
        <section className="report-section"><div className="section-heading"><div><span>Evidence ledger</span><h2>{report.evidence.length} cited observations</h2></div><Pill tone="green">No unsupported claims</Pill></div><div className="evidence-list">{report.evidence.map((item) => <article key={item.id}><Wrench size={16} /><div><strong>{item.fact}</strong><small>{item.source} · {item.citation.locator}</small></div><Pill>{Math.round(item.confidence * 100)}%</Pill></article>)}</div></section>
        <section className="report-section"><div className="section-heading"><div><span>Safe remediation</span><h2>{formatName(report.remediation.risk)} risk plan</h2></div><Pill tone="amber">{report.review.requires_human_approval ? 'Human approval' : 'No gate'}</Pill></div><div className="plan-columns"><div><h3>Immediate actions</h3>{report.remediation.immediate_actions.map((item) => <p key={item}><CircleDot />{item}</p>)}</div><div><h3>Verification checklist</h3>{report.remediation.verification_checklist.map((item) => <p key={item}><Check />{item}</p>)}</div></div></section>
      </> : <Empty icon={RefreshCw} title="Investigation is preparing" detail="Refresh to load the latest report checkpoint." />}
    </div><aside className="timeline"><div className="panel-head"><div><span>Live timeline</span><h2>{events.length} events</h2></div><button onClick={() => go('spans')}>Spans <ArrowRight size={13} /></button></div>{events.map((event) => <article key={event.id}><i className={event.outcome || event.status || ''} /><div><strong>{event.node ? formatName(event.node) : formatName(event.status || event.type)}</strong><p>{event.detail || event.message || (event.type === 'approval' ? 'Human approval gate reached' : 'Workflow event')}</p><small>#{event.sequence} · {new Date(event.timestamp).toLocaleTimeString()}</small></div></article>)}</aside></div>
  </>
}

function Spans({ run, events }: { run: Run | null; events: RunEvent[] }) {
  return <><PageTitle eyebrow="Trace view" title="Every decision leaves a trail." detail="Normalized agent, tool, policy, checkpoint, and approval events stay connected to one trace." />
    {run ? <article className="panel span-tree"><div className="trace-root"><Activity /><span><strong>workflow.run</strong><small>{run.trace_id}</small></span><Pill tone="green">{run.status}</Pill></div><div className="trace-children">{events.map((event) => <div key={event.id}><span className="tree-line" /><span className="span-icon">{event.type === 'approval' ? <ShieldCheck /> : event.node ? <Bot /> : <CircleDot />}</span><span><strong>{event.node || `workflow.${event.type}`}</strong><small>{event.detail || event.message || event.status}</small></span><code>#{event.sequence}</code></div>)}</div></article> : <Empty icon={Route} title="No trace selected" detail="Start an incident to inspect its normalized spans." />}
  </>
}

function Approvals({ items, onDecide, loading }: { items: Approval[]; onDecide: (item: Approval, approve: boolean) => void; loading: boolean }) {
  return <><PageTitle eyebrow="Governance" title="Risk pauses here." detail="Production actions remain inert until an authorized human reviews the evidence and plan." />
    {items.length ? <div className="approval-list">{items.map((item) => <article key={item.approval_id} className={item.status}><div className="approval-icon"><ShieldCheck /></div><div className="approval-copy"><div><h2>Production rollback review</h2><Pill tone={item.status === 'pending' ? 'amber' : item.status === 'approved' ? 'green' : 'neutral'}>{item.status}</Pill></div><p>Run {item.run_id.slice(0, 8)} · {formatName(item.risk)} risk</p><small>{JSON.parse(item.action).join(' · ')}</small></div>{item.status === 'pending' ? <div className="approval-actions"><button disabled={loading} onClick={() => onDecide(item, false)}><X size={16} /> Reject</button><button className="primary" disabled={loading} onClick={() => onDecide(item, true)}><Check size={16} /> Approve</button></div> : null}</article>)}</div> : <Empty icon={ShieldCheck} title="No approvals yet" detail="Medium and high-risk production plans will appear here." />}
  </>
}

function Evaluations({ results, onRun, loading }: { results: Evaluation[]; onRun: (framework: Framework) => void; loading: boolean }) {
  return <><PageTitle eyebrow="Release quality" title="Behavior, not vibes." detail="Twelve deterministic cases grade evidence, citations, policy, budgets, latency, and framework equivalence." action={<div className="title-actions"><button disabled={loading} onClick={() => onRun('langgraph')}><GitBranch size={16} /> Run LangGraph</button><button className="primary" disabled={loading} onClick={() => onRun('strands')}><Sparkles size={16} /> Run Strands</button></div>} />
    {results.length ? <div className="evaluation-grid">{results.map((result) => <article className="panel" key={result.evaluation_id}><div className="score-ring" style={{ '--score': `${result.pass_rate * 360}deg` } as CSSProperties}><span>{Math.round(result.pass_rate * 100)}<small>%</small></span></div><div><span>{formatName(result.framework)}</span><h2>{result.passed} of {result.cases} cases passed</h2><div className="case-dots">{result.results.map((item) => <i className={item.passed ? 'pass' : 'fail'} title={item.case_id} key={item.case_id} />)}</div><small>Evaluation {result.evaluation_id.slice(0, 8)}</small></div></article>)}</div> : <Empty icon={ListChecks} title="Quality gate is ready" detail="Run both frameworks against the seeded adversarial dataset." />}
  </>
}

function Health({ status }: { status: string }) {
  const services = ['Platform API', 'Durable database', 'Redis worker queue', 'Observability MCP', 'Deployments MCP', 'Knowledge MCP', 'Remote review agent', 'OpenTelemetry export']
  return <><PageTitle eyebrow="Platform health" title="Local-first, production-shaped." detail="The readiness view separates core API health from optional local observability services." />
    <div className="health-hero"><div className={`pulse ${status}`}><HeartPulse /></div><div><span>Core readiness</span><h2>{status === 'ready' ? 'Platform is ready' : 'Platform needs attention'}</h2><p>Local deterministic execution does not require cloud credentials or paid model calls.</p></div><Pill tone={status === 'ready' ? 'green' : 'amber'}>{status}</Pill></div>
    <div className="health-grid">{services.map((service, index) => <article key={service}><span className={index < 2 && status !== 'ready' ? 'warn' : 'ok'}>{index < 2 && status !== 'ready' ? <AlertTriangle /> : <Check />}</span><div><strong>{service}</strong><small>{index < 2 ? 'Required' : 'Compose profile'}</small></div><Pill>{index < 2 ? status : 'configured'}</Pill></article>)}</div>
    <div className="health-links"><a href="http://localhost:16686" target="_blank" rel="noreferrer"><Activity /> Jaeger traces <ArrowRight /></a><a href="http://localhost:3000" target="_blank" rel="noreferrer"><Gauge /> Grafana dashboards <ArrowRight /></a><a href="/docs" target="_blank" rel="noreferrer"><TerminalSquare /> OpenAPI reference <ArrowRight /></a></div>
  </>
}
