import React, { useEffect, useState } from 'react';
import { AlertTriangle, Check, ChevronRight, Download, Fingerprint, GitBranch, LockKeyhole, ShieldCheck, Search, BadgeCheck } from 'lucide-react';
import Graph from './Graph.jsx';

export const statusClass = s => (s || '').toLowerCase().replaceAll('_', '-');
export const Status = ({ value }) => <span className={`status ${statusClass(value)}`}>{value?.replaceAll('_', ' ')}</span>;
const pct = n => `${Math.round(n * 100)}%`;
const TABS = [['reasoning', 'Reasoning path'], ['graph', 'Evidence graph'], ['evidence', 'Evidence & checks'], ['trace', 'Machine trace (JSON)'], ['outcome', 'Outcome & learning']];

export function ConfidenceCard({ c, gated }) {
  const f = c.factors || {};
  return <div className="conf-card">
    <div className="eyebrow">CALIBRATED CONFIDENCE · P(decision judged correct)</div>
    <div className="conf-value">{pct(c.value)}<small> [{pct(c.low)} – {pct(c.high)}]</small></div>
    <div className="conf-bar"><i className="band" style={{ left: `${c.low * 100}%`, width: `${(c.high - c.low) * 100}%` }} /><i className="dot" style={{ left: `${c.value * 100}%` }} /><i className="gate" style={{ left: '75%' }} title="Auto-approval gate 75%" /></div>
    <div className="conf-meta">
      <span className={`mini-tag ${c.status === 'calibrated' ? 'ok' : 'warn'}`}>{c.status.replace('_', ' ').toUpperCase()}</span>
      <span>{c.observations.n} labelled outcome(s) for pattern <code>{c.signature}</code></span>
    </div>
    {c.status === 'prior_only' && <small className="conf-note">Cold start: no outcomes recorded for this pattern yet, so this is the evidence-quality prior only.</small>}
    {gated && <small className="conf-note bad">Auto-approval blocked: confidence fell below the 75% gate (learned from past outcomes).</small>}
    <div className="factor-row">{[['Sufficiency', f.evidence_sufficiency], ['Extraction', f.extraction_reliability], ['Match certainty', f.match_certainty]].map(([k, v]) => <div key={k}><small>{k}</small><b>{v != null ? pct(v) : '—'}</b></div>)}</div>
  </div>;
}

function Reasoning({ d, onJump }) {
  return <div className="two-col wide-left">
    <section className="panel"><div className="panel-head"><div><div className="eyebrow">AUDIT TRAIL</div><h2>Reasoning path <span className="count">{d.reasoning_path.length}</span></h2></div></div>
      <ol className="path">{d.reasoning_path.map(s => <li key={s.step} className={`path-${s.type.toLowerCase()}`}>
        <span className="path-type">{s.type.replace('_', ' ')}</span><p>{s.statement}</p>
        {(s.evidence_ids.length > 0 || s.rule_ids.length > 0) && <div className="chips">{s.evidence_ids.map(e => <code key={e} className="chip ev">{e}</code>)}{s.rule_ids.map(r => <code key={r} className="chip rule">{r}</code>)}</div>}
      </li>)}</ol></section>
    <div>
      <section className="panel"><div className="panel-head"><div><div className="eyebrow">CONFLICTING EVIDENCE</div><h2>Conflicts</h2></div></div>
        {d.conflicts.length ? d.conflicts.map(c => <div className="conflict-card" key={c.id}><div><AlertTriangle size={15} /><b>{c.type.replaceAll('_', ' ')}</b><span className="mini-tag danger">{c.severity}</span></div><p>{c.message}</p><small>{c.evidence_ids.join(' ↔ ')} · {c.values.join(' vs ')}</small></div>) : <div className="good-empty"><BadgeCheck size={18} /> No contradictions in the supplied records.</div>}</section>
      <section className="panel"><div className="panel-head"><div><div className="eyebrow">UNCERTAINTY & MISSING INFORMATION</div><h2>What the engine is unsure about</h2></div></div>
        {d.uncertainty.map(u => <div className="unc-row" key={u.id}><span className={`mini-tag ${u.severity === 'HIGH' ? 'danger' : 'warn'}`}>{u.severity}</span><span>{u.description}</span></div>)}
        {d.missing_evidence.map(m => <div className="unc-row" key={m}><span className="mini-tag warn">MISSING</span><span>{m}</span></div>)}
        {!d.uncertainty.length && !d.missing_evidence.length && <div className="good-empty"><BadgeCheck size={18} /> No uncertainty signals and no missing evidence.</div>}</section>
      <section className="panel"><div className="panel-head"><div><div className="eyebrow">POLICY CONSTRAINTS</div><h2>Rules governing this decision</h2></div></div>
        {d.policy_constraints.map(p => <div className={`pol-row ${p.decisive ? 'decisive' : ''}`} key={p.id}><code>{p.id}</code><span>{p.text}</span>{p.decisive && <span className="mini-tag ok">DECISIVE</span>}</div>)}</section>
    </div>
  </div>;
}

function EvidenceChecks({ d }) {
  return <div className="two-col">
    <section className="panel"><div className="panel-head"><div><div className="eyebrow">SOURCE PROVENANCE</div><h2>Evidence register <span className="count">{d.evidence.length}</span></h2></div></div>
      <div className="evidence-list">{d.evidence.map(e => <div className="evidence-row" key={e.evidence_id} id={e.evidence_id}><div className={`evidence-dot ${statusClass(e.status)}`} /><div className="evidence-body"><b>{e.evidence_id} · {e.field.replaceAll('_', ' ')}</b><small>{e.source_type} · {e.source_id}{e.file_sha256 ? ` · sha256 ${e.file_sha256.slice(0, 10)}…` : ''}</small>{e.snippet && <small className="snip">“{e.snippet}”</small>}</div><div className="evidence-value">{String(e.value)}</div>{e.extraction_confidence != null && <span className={`mini-tag ${e.extraction_confidence < .85 ? 'warn' : 'ok'}`}>{pct(e.extraction_confidence)}</span>}{e.status === 'CONFLICTED' && <span className="mini-tag danger">CONFLICT</span>}</div>)}</div></section>
    <section className="panel"><div className="panel-head"><div><div className="eyebrow">VALIDATION</div><h2>Policy checks <span className="count">{d.policy_checks.length}</span></h2></div></div>
      <div className="checks">{d.policy_checks.map(c => <div className="check-row" key={c.rule_id}><div className={`check-icon ${statusClass(c.result)}`}>{c.result === 'PASSED' ? <Check size={14} /> : <AlertTriangle size={14} />}</div><div><b>{c.description}</b><small>{c.details}</small>{c.evidence_ids?.length > 0 && <div className="chips">{c.evidence_ids.map(e => <code key={e} className="chip ev">{e}</code>)}{c.policy_ref && <code className="chip rule">{c.policy_ref}</code>}</div>}</div><span className={`check-result ${statusClass(c.result)}`}>{c.result}</span></div>)}</div></section>
  </div>;
}

function TraceJson({ trace }) {
  const text = trace ? JSON.stringify(trace, null, 2) : '';
  const download = () => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type: 'application/json' })); a.download = `${trace.decision_id}-trace.json`; a.click(); };
  if (!trace) return <div className="panel"><div className="empty"><span>Loading trace…</span></div></div>;
  return <section className="panel"><div className="panel-head"><div><div className="eyebrow">{trace.schema}</div><h2>Machine-readable decision trace</h2><p>Evidence → reasoning → uncertainty → conflicts → policy → decision → outcome, in one document.</p></div><button className="secondary-btn" onClick={download}><Download size={14} /> Download JSON</button></div>
    <div className="trace-integrity"><Fingerprint size={15} /> trace hash <code>{trace.integrity.trace_hash.slice(0, 24)}…</code>{trace.integrity.recomputed_matches ? <span className="mini-tag ok">RECOMPUTED · MATCHES</span> : <span className="mini-tag danger">HASH MISMATCH</span>}</div>
    <pre className="json">{text}</pre></section>;
}

function Outcome({ d, api, onChange }) {
  const [form, setForm] = useState({ actual_outcome: 'CORRECT', actual_decision: 'APPROVE', outcome_event: '', notes: '', cf: false, cf_type: 'invoice', cf_field: 'amount', cf_value: '' });
  const [busy, setBusy] = useState(false), [err, setErr] = useState('');
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  const o = d.outcome && d.outcome.actual_outcome !== 'PENDING' ? d.outcome : null;
  async function submit() {
    setBusy(true); setErr('');
    try {
      const body = { actual_outcome: form.actual_outcome, notes: form.notes, outcome_event: form.outcome_event };
      if (form.actual_outcome === 'INCORRECT') {
        body.actual_decision = form.actual_decision;
        if (form.cf && form.cf_value !== '') { const num = Number(form.cf_value); body.corrected_fields = [{ source_type: form.cf_type, field: form.cf_field, true_value: Number.isNaN(num) ? form.cf_value : num }]; }
      }
      await api(`/api/decisions/${d.decision_id}/feedback`, { method: 'POST', body: JSON.stringify(body) });
      await onChange();
    } catch (e) { setErr(String(e.message).replace(/^\{"detail":"?|"?\}$/g, '')); } finally { setBusy(false); }
  }
  return <div className="two-col">
    <section className="panel"><div className="panel-head"><div><div className="eyebrow">POST-DECISION OUTCOME</div><h2>{o ? 'Predicted vs actual' : 'Record what actually happened'}</h2></div></div>
      {o ? <>
        <div className="vs"><div><small>PREDICTED</small><Status value={o.predicted} /></div><span className={`vs-mark ${o.match ? 'ok' : 'bad'}`}>{o.match ? 'MATCH' : 'MISMATCH'}</span><div><small>ACTUAL</small><Status value={o.actual} /></div></div>
        {o.event && <p className="note-line">Event: {o.event}</p>}
        <div className="conf-update"><small>CONFIDENCE UPDATE · pattern <code>{o.confidence_update.signature}</code></small>
          <div><b>{pct(o.confidence_update.before)}</b> <ChevronRight size={14} /> <b className={o.confidence_update.delta < 0 ? 'neg' : 'pos'}>{pct(o.confidence_update.after)}</b> <span className={o.confidence_update.delta < 0 ? 'neg' : 'pos'}>({o.confidence_update.delta >= 0 ? '+' : ''}{(o.confidence_update.delta * 100).toFixed(1)} pts)</span></div>
          <small>Brier term for this prediction: {o.brier_term}. Future decisions with this pattern use the updated confidence.</small></div>
      </> : <div className="feedback-form">
        <label>Was the decision correct?<select value={form.actual_outcome} onChange={e => set('actual_outcome', e.target.value)}><option value="CORRECT">Yes — outcome confirmed the decision</option><option value="INCORRECT">No — it should have been different</option><option value="PENDING">Not known yet</option></select></label>
        {form.actual_outcome === 'INCORRECT' && <>
          <label>What should the decision have been?<select value={form.actual_decision} onChange={e => set('actual_decision', e.target.value)}>{['APPROVE', 'REJECT', 'ESCALATE', 'REQUEST_EVIDENCE'].filter(x => x !== d.decision).map(x => <option key={x}>{x}</option>)}</select></label>
          <label className="check-inline"><input type="checkbox" checked={form.cf} onChange={e => set('cf', e.target.checked)} /> A document field was extracted wrongly (enables counterfactual replay)</label>
          {form.cf && <div className="cf-row"><select value={form.cf_type} onChange={e => set('cf_type', e.target.value)}>{['invoice', 'purchase_order', 'goods_receipt', 'vendor_record'].map(x => <option key={x}>{x}</option>)}</select><input value={form.cf_field} onChange={e => set('cf_field', e.target.value)} placeholder="field" /><input value={form.cf_value} onChange={e => set('cf_value', e.target.value)} placeholder="true value" /></div>}
        </>}
        <input value={form.outcome_event} onChange={e => set('outcome_event', e.target.value)} placeholder="What happened? e.g. duplicate payment found in audit" />
        <textarea value={form.notes} onChange={e => set('notes', e.target.value)} placeholder="Optional notes…" />
        {err && <div className="alert danger"><AlertTriangle size={15} />{err}</div>}
        <button className="primary-btn" disabled={busy} onClick={submit}>{busy ? 'Recording…' : 'Record outcome & update confidence'}</button>
        <div className="micro-note"><LockKeyhole size={13} /> Learning is applied once per decision and written to the hash-chained audit log.</div>
      </div>}</section>
    <section className="panel"><div className="panel-head"><div><div className="eyebrow">ERROR ATTRIBUTION</div><h2>Which stage was responsible?</h2></div></div>
      {o?.attribution ? <>
        <div className="attr-head"><b>{o.attribution.category.replaceAll('_', ' ')}</b><span className="mini-tag">{o.attribution.stage.replace('_', ' ').toUpperCase()}</span><span className={`mini-tag ${o.attribution.verified ? 'ok' : 'warn'}`}>{o.attribution.verified ? 'VERIFIED BY REPLAY' : 'HEURISTIC'}</span></div>
        <p className="attr-text">{o.attribution.explanation}</p>
        {o.attribution.components?.length > 0 && <div className="chips">{o.attribution.components.map(c => <code key={c} className="chip rule">{c}</code>)}</div>}
        {o.attribution.counterfactuals?.length > 0 && <table className="cf-table"><thead><tr><th>COUNTERFACTUAL REPLAY</th><th>NEW DECISION</th><th>= ACTUAL?</th></tr></thead><tbody>{o.attribution.counterfactuals.map((c, i) => <tr key={i}><td>{c.change}</td><td><Status value={c.new_decision} /></td><td>{c.matches_actual ? <Check size={14} className="pos" /> : '—'}</td></tr>)}</tbody></table>}
        <div className="reco"><b>Recommended action</b><p>{o.attribution.recommended_action}</p></div>
      </> : <div className="empty"><Search size={22} /><b>{o ? 'No error to attribute' : 'Awaiting outcome'}</b><span>{o ? 'The decision matched the actual outcome.' : 'If the decision turns out wrong, the engine replays the case with counterfactual changes to find the responsible stage.'}</span></div>}</section>
  </div>;
}

export default function Inspector({ selected: d, onBack, api, refresh, PageTitle, Empty, initialTab }) {
  const [tab, setTab] = useState(initialTab || 'reasoning');
  const [trace, setTrace] = useState(null), [graph, setGraph] = useState(null);
  const key = d ? `${d.decision_id}:${d.outcome?.recorded_at || ''}` : '';
  useEffect(() => { if (!d) return; setTrace(null); setGraph(null); api(`/api/decisions/${d.decision_id}/trace`).then(setTrace).catch(() => {}); api(`/api/decisions/${d.decision_id}/graph`).then(setGraph).catch(() => {}); }, [key]);
  if (!d) return <><PageTitle eyebrow="WORKSPACE / INSPECTOR" title="Decision inspector" desc="Select a decision from the history to inspect it." /><div className="panel"><Empty icon={Search} title="No decision selected" text="Run a scenario or open a previous decision." /></div></>;
  return <>
    <PageTitle eyebrow="DECISION / INSPECTOR" title={d.case_name} desc={`${d.decision_id} · Created ${new Date(d.created_at).toLocaleString()}${d.synthetic ? ' · SYNTHETIC' : ''}`} action={<button className="secondary-btn" onClick={onBack}>← All decisions</button>} />
    <div className="decision-hero"><div><div className="eyebrow">ENGINE DECISION</div><div className="hero-decision"><Status value={d.decision} />{d.gated && <span className="mini-tag danger">CONFIDENCE-GATED</span>}{d.proposed_decision !== d.decision && <small> rules proposed <Status value={d.proposed_decision} /></small>}</div><p>{d.rationale}</p>
      <div className="hero-hash"><ShieldCheck size={14} /> audit hash <code>{d.audit_hash?.slice(0, 20)}…</code></div></div><ConfidenceCard c={d.confidence} gated={d.gated} /></div>
    <div className="tabs">{TABS.map(([id, label]) => <button key={id} className={tab === id ? 'on' : ''} onClick={() => setTab(id)}>{label}{id === 'outcome' && d.outcome && d.outcome.actual_outcome !== 'PENDING' && <i className={d.outcome.match ? 'ok' : 'bad'} />}</button>)}</div>
    {tab === 'reasoning' && <Reasoning d={d} />}
    {tab === 'graph' && <section className="panel">{graph ? <Graph graph={graph} /> : <div className="empty"><span>Loading graph…</span></div>}</section>}
    {tab === 'evidence' && <EvidenceChecks d={d} />}
    {tab === 'trace' && <TraceJson trace={trace} />}
    {tab === 'outcome' && <Outcome d={d} api={api} onChange={refresh} />}
  </>;
}
