import React, { useEffect, useState } from 'react';
import { Activity, AlertTriangle, BrainCircuit, Check, ChevronRight, CircleHelp, ClipboardList, FileText, Fingerprint, LayoutDashboard, LockKeyhole, Network, RefreshCw, ShieldCheck, TrendingUp, Upload, Workflow, Sparkles } from 'lucide-react';
import Inspector, { Status } from './components/Inspector.jsx';
import Learning from './components/Learning.jsx';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export default function App() {
  const [page, setPage] = useState('overview');
  const [scenarios, setScenarios] = useState([]);
  const [decisions, setDecisions] = useState([]);
  const [metrics, setMetrics] = useState(null);
  const [report, setReport] = useState(null);
  const [selected, setSelected] = useState(null);
  const [tabHint, setTabHint] = useState('reasoning');
  const [scenario, setScenario] = useState('matched');
  const [busy, setBusy] = useState(false);
  const [simBusy, setSimBusy] = useState(false);
  const [simResult, setSimResult] = useState(null);
  const [toast, setToast] = useState('');
  const [audit, setAudit] = useState(null);
  const [auditEvents, setAuditEvents] = useState([]);
  const [tamperResult, setTamperResult] = useState(null);
  const [error, setError] = useState('');
  const [uploadBusy, setUploadBusy] = useState(false);

  async function api(path, options = {}) {
    const r = await fetch(`${API}${path}`, { headers: { 'Content-Type': 'application/json', ...(options.headers || {}) }, ...options });
    if (!r.ok) throw new Error((await r.text()) || `Request failed: ${r.status}`);
    return r.json();
  }
  async function refresh() {
    try {
      const [s, d, m, a, rep, ev] = await Promise.all([api('/api/scenarios'), api('/api/decisions'), api('/api/metrics'), api('/api/audit/verify'), api('/api/learning/report'), api('/api/audit/events')]);
      setScenarios(s); setDecisions(d); setMetrics(m); setAudit(a); setReport(rep); setAuditEvents(ev.slice(0, 40)); setError('');
      setSelected(cur => cur ? (d.find(x => x.decision_id === cur.decision_id) || cur) : cur);
    } catch (e) { setError('API connection unavailable. Start the FastAPI backend on port 8000.'); }
  }
  useEffect(() => { refresh(); const t = setInterval(refresh, 6000); return () => clearInterval(t); }, []);

  const open = (d, tab = 'reasoning') => { setSelected(d); setTabHint(tab); setPage('inspector'); };
  async function runScenario(id = scenario) {
    setBusy(true); setToast('');
    try { const result = await api(`/api/analyze/scenario/${id}`, { method: 'POST' }); open(result); setToast('Decision generated, trace hashed and audit event recorded.'); await refresh(); }
    catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  async function analyzeUploads(formData) {
    setUploadBusy(true); setError(''); setToast('');
    try {
      const response = await fetch(`${API}/api/documents/analyze-three-way`, { method: 'POST', body: formData });
      if (!response.ok) { const body = await response.json().catch(() => ({ detail: 'Upload failed' })); throw new Error(body.detail || 'Upload failed'); }
      open(await response.json()); setToast('Documents extracted with per-field confidence and file hashes; decision traced and audited.'); await refresh();
    } catch (e) { setError(e.message); } finally { setUploadBusy(false); }
  }
  async function simulate() {
    setSimBusy(true); setError('');
    try { const r = await api('/api/demo/simulate-history?n=60&seed=7', { method: 'POST' }); setSimResult(r); setToast(`Simulated ${r.cases} labelled historical cases through the real engine.`); await refresh(); }
    catch (e) { setError(e.message); } finally { setSimBusy(false); }
  }
  async function resetDemo() {
    if (!window.confirm('Delete all decisions, outcomes, calibration and audit events from this demo database?')) return;
    try { await api('/api/demo/reset', { method: 'POST' }); setSelected(null); setSimResult(null); setTamperResult(null); setToast('Demo data reset.'); await refresh(); } catch (e) { setError(e.message); }
  }
  async function tamper() {
    try { setTamperResult(await api('/api/demo/tamper', { method: 'POST' })); } catch (e) { setError(e.message); }
  }

  const nav = [['overview', 'Overview', LayoutDashboard], ['upload', 'Upload documents', Upload], ['decisions', 'Decisions', ClipboardList], ['graph', 'Evidence graph', Network], ['learning', 'Learning', BrainCircuit], ['audit', 'Audit chain', Fingerprint]];
  const latest = decisions[0];
  const go = id => { if (id === 'graph') { if (latest) open(selected || latest, 'graph'); else setPage('graph'); } else setPage(id); };
  const crumb = page === 'inspector' ? 'Decision inspector' : nav.find(x => x[0] === page)?.[1];
  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark"><ShieldCheck size={21} /></div><div><b>TRUSTCHAIN</b><small>SELF-AUDITING AI DECISIONS</small></div></div>
      <div className="workspace"><span className="live-dot" /> DEMO WORKSPACE <span className="chev">⌄</span></div>
      <div className="nav-label">WORKSPACE</div>
      {nav.map(([id, label, Icon]) => <button key={id} className={`nav-item ${(page === id || (id === 'graph' && page === 'inspector' && tabHint === 'graph')) ? 'active' : ''}`} onClick={() => go(id)}><Icon size={17} />{label}{id === 'decisions' && <span className="nav-count">{decisions.length}</span>}</button>)}
      <div className="side-bottom"><div className="secure"><LockKeyhole size={15} /><div><b>Rules decide, AI assists</b><small>Confidence is learned, not asserted</small></div></div><div className="user"><div className="avatar">VA</div><div><b>Analyst</b><small>Local demo session</small></div></div></div>
    </aside>
    <main className="main">
      <header className="topbar"><div className="crumb">Workspace <ChevronRight size={14} /> <b>{crumb}</b></div><div className="top-actions"><span className="api-state"><i /> {error ? 'API offline' : 'API connected'}</span><button className="icon-btn" onClick={refresh} title="Refresh"><RefreshCw size={16} /></button><div className="avatar small">VA</div></div></header>
      <div className="content">
        {error && <div className="alert danger"><AlertTriangle size={17} />{error}<button onClick={() => setError('')}>×</button></div>}
        {toast && <div className="alert success"><Check size={17} />{toast}<button onClick={() => setToast('')}>×</button></div>}
        {page === 'overview' && <Overview metrics={metrics} report={report} decisions={decisions} onRun={runScenario} scenarios={scenarios} scenario={scenario} setScenario={setScenario} busy={busy} onOpen={d => open(d)} onLearn={() => setPage('learning')} />}
        {page === 'upload' && <DocumentUpload busy={uploadBusy} onAnalyze={analyzeUploads} />}
        {page === 'decisions' && <Decisions decisions={decisions} onOpen={d => open(d)} />}
        {page === 'graph' && <><PageTitle eyebrow="WORKSPACE / PROVENANCE" title="Evidence graph" desc="Run a scenario to see how documents, evidence, policy checks, conflicts and the decision connect." /><div className="panel"><Empty icon={Network} title="No decisions yet" text="Run a scenario from the overview." /></div></>}
        {page === 'inspector' && <Inspector key={`${selected?.decision_id}-${tabHint}`} selected={selected} initialTab={tabHint} onBack={() => setPage('decisions')} api={api} refresh={refresh} PageTitle={PageTitle} Empty={Empty} />}
        {page === 'learning' && <Learning report={report} onSimulate={simulate} onReset={resetDemo} busy={simBusy} PageTitle={PageTitle} Stat={Stat} Empty={Empty} simResult={simResult} />}
        {page === 'audit' && <Audit audit={audit} events={auditEvents} onTamper={tamper} tamperResult={tamperResult} />}
        <footer>TrustChain AI <span>Evidence-first, self-auditing decision infrastructure</span><span className="footer-right">v2.0 · SYNTHETIC DATA ONLY</span></footer>
      </div>
    </main>
  </div>;
}

function DocumentUpload({busy,onAnalyze}) {
 const [invoice,setInvoice]=useState(null), [po,setPo]=useState(null), [gr,setGr]=useState(null), [vendor,setVendor]=useState(null), [caseName,setCaseName]=useState('Three-way procurement verification'), [tolerance,setTolerance]=useState('0');
 function submit(e){e.preventDefault(); if(!invoice||!po||!gr)return; const data=new FormData(); data.append('invoice_pdf',invoice); data.append('purchase_order_pdf',po); data.append('goods_receipt_pdf',gr); if(vendor)data.append('vendor_record_pdf',vendor); data.append('case_name',caseName); data.append('tolerance_percent',tolerance); onAnalyze(data); }
 return <><PageTitle eyebrow="WORKSPACE / DOCUMENT INTAKE" title="Three-way procurement verification" desc="Upload an invoice, purchase order and goods receipt. VERITAS extracts labelled fields and checks what was billed, authorized and received."/>
  <form className="panel upload-panel" onSubmit={submit}>
   <div className="upload-grid">
    <label className="upload-drop"><FileText size={25}/><b>1. Invoice PDF</b><span>Supplier bill and total amount</span><input type="file" accept="application/pdf,.pdf" onChange={e=>setInvoice(e.target.files?.[0]||null)}/><strong>{invoice?invoice.name:'Select invoice PDF'}</strong></label>
    <label className="upload-drop"><FileText size={25}/><b>2. Purchase order PDF</b><span>Authorized amount and ordered quantity</span><input type="file" accept="application/pdf,.pdf" onChange={e=>setPo(e.target.files?.[0]||null)}/><strong>{po?po.name:'Select purchase-order PDF'}</strong></label>
    <label className="upload-drop"><FileText size={25}/><b>3. Goods receipt PDF</b><span>Received quantity and delivery reference</span><input type="file" accept="application/pdf,.pdf" onChange={e=>setGr(e.target.files?.[0]||null)}/><strong>{gr?gr.name:'Select goods-receipt PDF'}</strong></label>
    <label className="upload-drop"><FileText size={25}/><b>4. Vendor master (optional)</b><span>Registered supplier identity and status</span><input type="file" accept="application/pdf,.pdf" onChange={e=>setVendor(e.target.files?.[0]||null)}/><strong>{vendor?vendor.name:'Select vendor master PDF'}</strong></label>
   </div>
   <div className="upload-fields"><label>CASE NAME<input value={caseName} onChange={e=>setCaseName(e.target.value)} required/></label><label>AMOUNT TOLERANCE (%)<input type="number" min="0" max="100" step="0.1" value={tolerance} onChange={e=>setTolerance(e.target.value)}/></label></div>
   <button className="primary-btn" disabled={busy||!invoice||!po||!gr}>{busy?<RefreshCw className="spin" size={17}/>:<Upload size={17}/>} {busy?'Extracting and verifying…':'Run three-way verification'}</button>
   <div className="upload-note"><ShieldCheck size={16}/><span><b>Evidence-first processing.</b> Invoice amount is compared with the PO; received quantity is compared with ordered quantity. Rules-based results remain subject to human review.</span></div>
   <div className="upload-note warning"><AlertTriangle size={16}/><span>Selectable-text PDFs work by default. Scanned PDFs use optional local Tesseract OCR when installed. Optional LLM enrichment requires VERITAS_LLM_API_KEY; rules remain authoritative. Include labelled fields such as Vendor:, Total:, Quantity:, and Received quantity:. Maximum 12 MB per PDF.</span></div>
  </form>
 </>;
}

function PageTitle({eyebrow,title,desc,action}){return <div className="page-title"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{desc}</p></div>{action}</div>}
function Stat({label,value,sub,Icon,tone='blue'}){return <div className="stat-card"><div className={`stat-icon ${tone}`}><Icon size={18}/></div><div className="stat-label">{label}</div><div className="stat-value">{value??'—'}</div><div className="stat-sub">{sub}</div></div>}

function Empty({icon:Icon,title,text}){return <div className="empty"><Icon size={25}/><b>{title}</b><span>{text}</span></div>}
function Overview({ metrics, report, decisions, onRun, scenarios, scenario, setScenario, busy, onOpen, onLearn }) {
  const m = metrics;
  return <>
    <PageTitle eyebrow="COMMAND CENTER / OVERVIEW" title="Decision intelligence" desc="Every decision explains itself, states how sure it is, and is checked against what actually happened." action={<div className="system-pill"><span /> SYSTEM OPERATIONAL</div>} />
    <div className="stats-grid">
      <Stat label="Total decisions" value={m?.total_decisions ?? 0} sub={`${m?.gated_decisions ?? 0} blocked by confidence gate`} Icon={ClipboardList} />
      <Stat label="Average confidence" value={`${Math.round((m?.average_confidence ?? 0) * 100)}%`} sub="Calibrated, outcome-updated" Icon={TrendingUp} tone="purple" />
      <Stat label="Outcome accuracy" value={m?.accuracy != null ? `${Math.round(m.accuracy * 100)}%` : '—'} sub={`${m?.labelled_feedback ?? 0} outcomes labelled · Brier ${m?.brier_score ?? '—'}`} Icon={Activity} tone="green" />
      <Stat label="Audit integrity" value={m?.audit_integrity?.valid ? 'VALID' : 'CHECK'} sub={`${m?.audit_integrity?.events_checked ?? 0} events verified`} Icon={Fingerprint} tone={m?.audit_integrity?.valid ? 'green' : 'red'} />
    </div>
    <div className="main-grid">
      <section className="panel demo-panel"><div className="panel-head"><div><div className="eyebrow">LIVE WORKFLOW</div><h2>Run a decision scenario</h2><p>Choose a synthetic procurement case and inspect the full audit trail it produces.</p></div><div className="live-tag"><span /> READY</div></div>
        <label className="field-label">SELECT SCENARIO</label><div className="scenario-list">{scenarios.map(s => <button key={s.id} onClick={() => setScenario(s.id)} className={`scenario-option ${scenario === s.id ? 'chosen' : ''}`}><span className="radio-dot" /><span><b>{s.name}</b><small>{s.description}</small></span><ChevronRight size={16} /></button>)}</div>
        <button className="primary-btn full" disabled={busy || !scenarios.length} onClick={() => onRun()}>{busy ? <RefreshCw className="spin" size={17} /> : <Workflow size={17} />} {busy ? 'Analyzing evidence…' : 'Analyze evidence & generate decision'}</button>
        <div className="micro-note"><LockKeyhole size={13} /> Deterministic policy · source-linked evidence · calibrated confidence · hash-chained audit</div></section>
      <section className="panel"><div className="panel-head"><div><div className="eyebrow">LATEST ACTIVITY</div><h2>Recent decisions</h2></div></div>
        {decisions.length ? <div className="recent-list">{decisions.slice(0, 6).map(d => <button className="recent-row" key={d.decision_id} onClick={() => onOpen(d)}><div className={`decision-icon ${(d.decision || '').toLowerCase().replaceAll('_', '-')}`}><FileText size={16} /></div><div className="recent-info"><b>{d.case_name}</b><small>{d.decision_id} · confidence {Math.round(d.confidence.value * 100)}%{d.outcome?.match === false ? ' · outcome: MISMATCH' : d.outcome?.match ? ' · outcome: match' : ''}</small></div><Status value={d.decision} /><ChevronRight size={15} /></button>)}</div> : <Empty icon={Activity} title="No decisions yet" text="Run a scenario to create your first auditable decision." />}</section>
    </div>
    <div className="panel guide-panel"><div className="panel-head"><div><div className="eyebrow">3-MINUTE GUIDED DEMO</div><h2><Sparkles size={15} /> See the system audit and improve itself</h2></div></div>
      <ol className="guide"><li><b>Run “Amount mismatch”</b> → ESCALATE. Open the <i>Reasoning path</i> and <i>Evidence graph</i>; hover the conflict to trace it back to source documents.</li>
        <li><b>Run “Scanned invoice, amount mis-read”</b>, then in <i>Outcome &amp; learning</i> mark it wrong (should be APPROVE) and tick “field extracted wrongly” with true value 80000. Replay verifies an <b>extraction error</b>.</li>
        <li><b>Run “Matched invoice” twice</b>, marking each wrong (should be ESCALATE). The third run is <b>blocked by the confidence gate</b> — the system stopped trusting itself.</li>
        <li>Open <i>Learning</i> and click <b>Simulate 60 historical cases</b>: watch Brier score fall and rules’ precision emerge. Finish on <i>Audit chain</i> → tamper demo.</li></ol>
      <button className="text-btn" onClick={onLearn}>Open learning dashboard <ChevronRight size={14} /></button></div>
    <div className="disclaimer"><CircleHelp size={16} /><span><b>Honest confidence:</b> confidence is a Beta-posterior estimate that a decision will be judged correct, starting from an evidence-quality prior and updated by recorded outcomes. With few outcomes it is marked <i>prior only</i> or <i>learning</i>. Synthetic data only; human review is required for consequential decisions.</span></div>
  </>;
}
function Decisions({ decisions, onOpen }) {
  return <><PageTitle eyebrow="WORKSPACE / DECISIONS" title="Decision history" desc="Every decision includes its evidence, confidence, outcome and audit reference." /><div className="panel table-panel">{decisions.length ? <table><thead><tr><th>CASE</th><th>DECISION</th><th>CONFIDENCE</th><th>CONFLICTS</th><th>OUTCOME</th><th>CREATED</th><th /></tr></thead><tbody>{decisions.map(d => <tr key={d.decision_id}><td><b>{d.case_name}</b><div className="mono sub">{d.decision_id}</div></td><td><Status value={d.decision} />{d.gated && <span className="mini-tag danger gate-tag">GATED</span>}</td><td className="mono">{Math.round(d.confidence.value * 100)}% <small>({d.confidence.status.replace('_', ' ')})</small></td><td>{d.conflicts.length}</td><td>{d.outcome && d.outcome.actual_outcome !== 'PENDING' ? <span className={`mini-tag ${d.outcome.match ? 'ok' : 'danger'}`}>{d.outcome.match ? 'MATCH' : `SHOULD BE ${d.outcome.actual}`}</span> : <span className="sub">awaiting</span>}</td><td>{new Date(d.created_at).toLocaleString()}</td><td><button className="text-btn" onClick={() => onOpen(d)}>Inspect <ChevronRight size={14} /></button></td></tr>)}</tbody></table> : <Empty icon={ClipboardList} title="No decisions recorded" text="Run a scenario from the overview to get started." />}</div></>;
}
function Audit({ audit, events, onTamper, tamperResult }) {
  const t = tamperResult?.tampered_copy_verification;
  return <><PageTitle eyebrow="GOVERNANCE / AUDIT" title="Audit chain" desc="Every decision, outcome and learning update is a SHA-256 hash-linked event." action={<button className="secondary-btn danger-btn" onClick={onTamper}><AlertTriangle size={15} /> Run tamper demo</button>} />
    <div className="audit-summary"><div className={`audit-big ${audit?.valid ? 'ok' : 'bad'}`}><Fingerprint size={25} /><div><b>{audit?.valid ? 'CHAIN VERIFIED' : 'TAMPERING DETECTED'}</b><small>{audit?.valid ? `${audit?.events_checked || 0} events checked` : `Failure at sequence ${audit?.failed_sequence || '—'} · ${audit?.reason || ''}`}</small></div></div><div className="hash-box"><small>CHAIN HEAD</small><code>{audit?.head_hash || 'No events yet'}</code></div></div>
    {tamperResult && <div className="alert success"><ShieldCheck size={16} />Tamper demo on a <b>copy</b> of the chain: {t?.valid === false ? `detected at sequence ${t.failed_sequence} (${t.reason})` : 'no events to tamper with'}. The real chain is untouched and still {tamperResult.real_chain.valid ? 'valid' : 'invalid'}.</div>}
    <div className="panel"><div className="panel-head"><div><div className="eyebrow">EVENT LOG</div><h2>Latest events <span className="count">{events.length}</span></h2></div></div>
      {events.length ? <div className="audit-events">{events.map(e => <div className="audit-event" key={e.sequence}><div className="timeline-dot" /><div><b>#{e.sequence} · {e.event_type.replaceAll('_', ' ')}</b><small>{e.payload.decision_id} · {new Date(e.timestamp).toLocaleString()}{e.payload.attribution ? ` · attributed: ${e.payload.attribution}` : ''}</small><code>{e.hash}</code></div>{e.payload.decision && <Status value={e.payload.decision} />}{e.payload.match != null && <span className={`mini-tag ${e.payload.match ? 'ok' : 'danger'}`}>{e.payload.match ? 'MATCH' : 'MISMATCH'}</span>}</div>)}</div> : <Empty icon={Fingerprint} title="No audit events" text="Decision events will appear here." />}</div>
    <div className="disclaimer"><AlertTriangle size={16} /><span>Hash chaining is tamper-<i>evident</i>, not tamper-proof: someone who can rewrite the whole chain can recompute hashes. Production deployments should anchor the head hash in external append-only storage.</span></div></>;
}
