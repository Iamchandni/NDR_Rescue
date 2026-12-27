import { FormEvent, useCallback, useEffect, useState } from "react";

type InboxItem = {
  conversation_id: string;
  awb: string;
  brand: string;
  city: string;
  reason: string;
  language: string | null;
  status: string;
  owner_mode: string;
  assigned_agent_id: string | null;
  updated_at: string;
};

type ConversationDetail = {
  conversation: InboxItem;
  messages: Array<{ id: string; direction: string; sender: string; text: string | null; status: string; created_at: string }>;
  outcome: { action: string; details: Record<string, unknown>; verified_at: string | null } | null;
  operations: Array<{ operation_type: string; state: string; tms_reference: string | null; error_code: string | null }>;
  timeline: Array<{ sequence: number; type: string; actor: string; payload: Record<string, unknown>; created_at: string }>;
};

type Metrics = {
  contacted?: number;
  contacted_within_30m?: number;
  resolved_count?: number;
  rescued_count?: number;
  rescued_percentage?: number | null;
  median_resolution_minutes?: number | null;
  rto_rate?: number | null;
  reattempt_success_rate?: number | null;
  llm_cost_inr_per_rescued?: number | null;
  channel_cost_inr_per_rescued?: number | null;
  cost_assumptions?: { llm_cost_per_customer_turn_inr?: number; channel_cost_per_outbound_message_inr?: number };
};

const apiBase = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";
const filterNames = ["brand", "city", "reason", "language", "status", "needs_human"] as const;
type FilterName = (typeof filterNames)[number];

export default function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem("ndr_ops_token") ?? "");
  const [tokenInput, setTokenInput] = useState("");
  const [apiStatus, setApiStatus] = useState("checking");
  const [items, setItems] = useState<InboxItem[]>([]);
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [filters, setFilters] = useState<Record<FilterName, string>>({ brand: "", city: "", reason: "", language: "", status: "", needs_human: "" });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const request = useCallback(async (path: string, init: RequestInit = {}) => {
    const headers = new Headers(init.headers);
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (init.body) headers.set("Content-Type", "application/json");
    const response = await fetch(`${apiBase}${path}`, {
      ...init,
      headers,
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail ?? `Request failed (${response.status})`);
    }
    return response.json();
  }, [token]);

  const refresh = useCallback(async () => {
    if (!token) return;
    const params = new URLSearchParams();
    Object.entries(filters).forEach(([key, value]) => {
      if (value) params.set(key, key === "needs_human" ? String(value === "true") : value);
    });
    const [inbox, metrics] = await Promise.all([
      request(`/api/ops/inbox?${params.toString()}`),
      request("/api/ops/metrics"),
    ]);
    setItems(inbox.items);
    setMetrics(metrics);
  }, [filters, request, token]);

  const [metrics, setMetrics] = useState<Metrics | null>(null);

  useEffect(() => {
    fetch(`${apiBase}/health/live`)
      .then((response) => setApiStatus(response.ok ? "live" : "unavailable"))
      .catch(() => setApiStatus("unavailable"));
  }, []);

  useEffect(() => {
    if (!token) return;
    refresh().catch((reason: Error) => setError(reason.message));
  }, [refresh, token]);

  const loadDetail = async (id: string) => {
    try {
      setError("");
      setDetail(await request(`/api/ops/conversations/${id}`));
    } catch (reason) {
      setError((reason as Error).message);
    }
  };

  const runAction = async (path: string, method = "POST", body?: unknown) => {
    if (!detail) return;
    setBusy(true);
    setError("");
    try {
      await request(`/api/ops/conversations/${detail.conversation.conversation_id}/${path}`, {
        method,
        ...(body ? { body: JSON.stringify(body) } : {}),
      });
      await refresh();
      await loadDetail(detail.conversation.conversation_id);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const sendMessage = async (event: FormEvent) => {
    event.preventDefault();
    if (!detail || !message.trim()) return;
    setBusy(true);
    setError("");
    try {
      await request(`/api/ops/conversations/${detail.conversation.conversation_id}/messages`, {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ text: message.trim() }),
      });
      setMessage("");
      await loadDetail(detail.conversation.conversation_id);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const assignAgent = () => {
    const agentId = window.prompt("Operations agent ID");
    if (agentId?.trim()) {
      void runAction("assignment", "POST", { agent_id: agentId.trim(), reason: "operations_assignment" });
    }
  };

  const login = (event: FormEvent) => {
    event.preventDefault();
    sessionStorage.setItem("ndr_ops_token", tokenInput);
    setToken(tokenInput);
    setTokenInput("");
    setError("");
  };

  return (
    <main className="shell">
      <header className="topbar">
        <div className="brand-mark">D</div>
        <div><p className="eyebrow">DELLIVERY OPERATIONS</p><h1>NDR Rescue</h1></div>
        <span className={`service-pill ${apiStatus}`}><span className="status-dot" />API {apiStatus}</span>
      </header>
      <section className="intro">
        <div><p className="eyebrow">OPERATIONS CONSOLE</p><h2>Non-delivery recovery</h2><p className="muted">Review failed deliveries, resolve customer requests, and take over conversations.</p></div>
        {!token ? (
          <form className="auth-form" onSubmit={login}><input aria-label="Operations token" type="password" placeholder="Operations token" value={tokenInput} onChange={(event) => setTokenInput(event.target.value)} /><button>Connect</button></form>
        ) : <button className="quiet-button" onClick={() => { sessionStorage.removeItem("ndr_ops_token"); setToken(""); setItems([]); setDetail(null); }}>Disconnect</button>}
      </section>
      {error && <div className="notice error" role="alert">{error}</div>}
      <section className="metric-grid" aria-label="Pilot metrics">
        <Metric title="Contacted" value={metrics?.contacted ?? 0} caption={`${metrics?.contacted_within_30m ?? 0} within 30 minutes; all NDR conversations are the denominator`} />
        <Metric title="Resolved" value={metrics?.resolved_count ?? 0} caption="Conversations at a terminal outcome" />
        <Metric title="Rescued" value={metrics?.rescued_percentage == null ? "?" : `${(metrics.rescued_percentage * 100).toFixed(1)}%`} caption={`${metrics?.rescued_count ?? 0} verified re-attempts, address fixes, or prepaid switches`} />
        <Metric title="Median resolution" value={metrics?.median_resolution_minutes == null ? "?" : `${metrics.median_resolution_minutes.toFixed(1)} min`} caption="From NDR creation to terminal resolution" />
        <Metric title="RTO rate" value={metrics?.rto_rate == null ? "?" : `${(metrics.rto_rate * 100).toFixed(1)}%`} caption="Needs final delivery outcome feed" />
        <Metric title="Re-attempt success" value={metrics?.reattempt_success_rate == null ? "?" : `${(metrics.reattempt_success_rate * 100).toFixed(1)}%`} caption="Needs final delivery scans" />
        <Metric title="LLM cost / rescued" value={metrics?.llm_cost_inr_per_rescued == null ? "?" : `?${metrics.llm_cost_inr_per_rescued.toFixed(2)}`} caption={`Assumed ?${metrics?.cost_assumptions?.llm_cost_per_customer_turn_inr ?? 0}/customer turn`} />
        <Metric title="Channel cost / rescued" value={metrics?.channel_cost_inr_per_rescued == null ? "?" : `?${metrics.channel_cost_inr_per_rescued.toFixed(2)}`} caption={`Assumed ?${metrics?.cost_assumptions?.channel_cost_per_outbound_message_inr ?? 0}/message`} />
      </section>
      <p className="metric-note">Rescued means a verified re-attempt, address fix, or prepaid switch. Costs use the displayed assumptions; the mock channel has no actual charge. RTO and re-attempt success need final delivery scans. Targets: contact &lt;30m, RTO &lt;24%, re-attempt success &gt;70%, median resolution &lt;2h, cost/rescue &lt;INR 10.</p>
      <section className="console-grid">
        <div className="inbox-panel panel">
          <div className="panel-heading"><div><p className="eyebrow">WORK QUEUE</p><h3>NDR inbox <span>{items.length}</span></h3></div><button className="icon-button" onClick={() => refresh().catch((reason: Error) => setError(reason.message))}>Refresh</button></div>
          <div className="filters">{filterNames.map((name) => name === "needs_human" ? <select key={name} aria-label="Filter by needs human" value={filters[name]} onChange={(event) => setFilters({ ...filters, [name]: event.target.value })}><option value="">Any owner</option><option value="true">Needs human</option><option value="false">AI handling</option></select> : <input key={name} aria-label={`Filter by ${name}`} placeholder={name[0].toUpperCase() + name.slice(1)} value={filters[name]} onChange={(event) => setFilters({ ...filters, [name]: event.target.value })} />)}</div>
          <div className="inbox-list">
            {!token && <div className="empty-row">Connect with an operations token to load conversations.</div>}
            {token && items.length === 0 && <div className="empty-row">No matching conversations.</div>}
            {items.map((item) => <button className={`inbox-row ${detail?.conversation.conversation_id === item.conversation_id ? "selected" : ""}`} key={item.conversation_id} onClick={() => loadDetail(item.conversation_id)}>
              <div className="row-top"><strong>{item.awb}</strong><span className={`status-tag ${item.status}`}>{item.status.replaceAll("_", " ")}</span></div>
              <div className="row-mid"><span>{item.brand}</span><span>{item.city}</span></div>
              <div className="row-bottom"><span>{item.reason?.replaceAll("_", " ")}</span><span>{item.language ?? "language unknown"}</span></div>
              <small>{item.owner_mode === "ai" ? "AI handling" : item.owner_mode === "human" ? `Assigned: ${item.assigned_agent_id ?? "ops"}` : item.owner_mode}</small>
            </button>)}
          </div>
        </div>
        <div className="detail-panel panel">
          {!detail ? <div className="detail-empty"><div className="empty-icon">↗</div><h3>Select a conversation</h3><p>Conversation messages, outcome, and shipment timeline will appear here.</p></div> : <>
            <div className="panel-heading detail-heading"><div><p className="eyebrow">SHIPMENT {detail.conversation.awb}</p><h3>{detail.conversation.brand} · {detail.conversation.city}</h3><p className="detail-subtitle">{detail.conversation.reason?.replaceAll("_", " ")} · {detail.conversation.language ?? "language unknown"}</p></div><span className={`status-tag ${detail.conversation.status}`}>{detail.conversation.status.replaceAll("_", " ")}</span></div>
            <div className="action-bar">
              <button disabled={busy || detail.conversation.owner_mode === "human"} onClick={() => runAction("takeover")}>Take over</button>
              <button className="secondary" disabled={busy} onClick={assignAgent}>Assign…</button>
              {detail.conversation.owner_mode === "human" ? <button className="secondary" disabled={busy} onClick={() => runAction("release")}>Release to AI</button> : <button className="secondary" disabled={busy} onClick={() => runAction("ai-control", "POST", { paused: true })}>Pause AI</button>}
              {detail.conversation.owner_mode === "paused" && <button className="secondary" disabled={busy} onClick={() => runAction("ai-control", "POST", { paused: false })}>Resume AI</button>}
            </div>
            <div className="detail-scroll">
              <section className="subsection"><h4>Conversation</h4><div className="messages">{detail.messages.map((item) => <article className={`message ${item.direction}`} key={item.id}><div>{item.text ?? "Encrypted message unavailable"}</div><small>{item.sender} · {item.status}</small></article>)}</div>
                {detail.conversation.owner_mode === "human" && <form className="compose" onSubmit={sendMessage}><textarea aria-label="Manual message" placeholder="Write a customer message" value={message} onChange={(event) => setMessage(event.target.value)} maxLength={4000} /><button disabled={busy || !message.trim()}>Queue message</button></form>}
              </section>
              <section className="subsection"><h4>Structured outcome</h4>{detail.outcome ? <div className="outcome-card"><strong>{detail.outcome.action.replaceAll("_", " ")}</strong><pre>{JSON.stringify(detail.outcome.details, null, 2)}</pre><small>{detail.outcome.verified_at ? `Verified ${new Date(detail.outcome.verified_at).toLocaleString()}` : "Awaiting verification"}</small></div> : <p className="muted compact">No outcome recorded.</p>}</section>
              <section className="subsection"><h4>TMS operations</h4>{detail.operations.length ? detail.operations.map((operation, index) => <div className="timeline-entry" key={`${operation.operation_type}-${index}`}><span className="timeline-dot" /><div><strong>{operation.operation_type.replaceAll("_", " ")}</strong><p>{operation.state}{operation.tms_reference ? ` · ${operation.tms_reference}` : ""}</p></div></div>) : <p className="muted compact">No operation recorded.</p>}</section>
              <section className="subsection"><h4>Shipment timeline</h4>{detail.timeline.length ? detail.timeline.map((event) => <div className="timeline-entry" key={event.sequence}><span className="timeline-dot" /><div><strong>{event.type.replaceAll("_", " ")}</strong><p>{event.actor} · {new Date(event.created_at).toLocaleString()}</p></div></div>) : <p className="muted compact">No timeline events.</p>}</section>
            </div>
          </>}
        </div>
      </section>
      <footer>Local pilot console · TMS and messaging adapters are mock-only until their contracts are verified</footer>
    </main>
  );
}

function Metric({ title, value, caption }: { title: string; value: string | number; caption: string }) {
  return <article className="metric-card"><span>{title}</span><strong>{value}</strong><small>{caption}</small></article>;
}
