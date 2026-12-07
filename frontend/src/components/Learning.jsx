import React from 'react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, ReferenceLine } from 'recharts';
import { Activity, BrainCircuit, FlaskConical, RefreshCw, Target, TrendingDown, Trash2, Lightbulb } from 'lucide-react';

const pct = n => (n == null ? '—' : `${Math.round(n * 100)}%`);
const f3 = n => (n == null ? '—' : n.toFixed(3));

export default function Learning({ report, onSimulate, onReset, busy, PageTitle, Stat, Empty, simResult }) {
  const r = report;
  const improved = r && r.brier_first_half != null && r.brier_second_half != null;
  return <>
    <PageTitle eyebrow="LEARNING / CALIBRATION" title="Outcome learning" desc="How post-decision outcomes change future confidence, which stage causes errors, and whether confidence is honest."
      action={<div className="btn-row"><button className="primary-btn" disabled={busy} onClick={onSimulate}>{busy ? <RefreshCw className="spin" size={15} /> : <FlaskConical size={15} />} Simulate 60 historical cases</button><button className="secondary-btn danger-btn" onClick={onReset}><Trash2 size={14} /> Reset demo data</button></div>} />
    {!r || r.labelled_outcomes === 0 ? <div className="panel"><Empty icon={BrainCircuit} title="No labelled outcomes yet" text="Record an outcome on any decision, or simulate historical cases to see the engine learn." /></div> : <>
      <div className="stats-grid">
        <Stat label="Labelled outcomes" value={r.labelled_outcomes} sub="Predictions checked against reality" Icon={Target} />
        <Stat label="Decision accuracy" value={pct(r.accuracy)} sub="Final decision matched actual" Icon={Activity} tone="green" />
        <Stat label="Brier score" value={f3(r.brier_score)} sub={improved ? `first half ${f3(r.brier_first_half)} → second half ${f3(r.brier_second_half)}` : 'lower is better'} Icon={TrendingDown} tone="purple" />
        <Stat label="Calibration error (ECE)" value={f3(r.expected_calibration_error)} sub="Gap between confidence and accuracy" Icon={BrainCircuit} tone="amber" />
      </div>
      {simResult && <div className="alert success"><Lightbulb size={16} />Simulated {simResult.cases} synthetic cases · Brier {f3(simResult.brier_first_half)} → {f3(simResult.brier_second_half)} · {simResult.note}</div>}
      <div className="two-col">
        <section className="panel"><div className="panel-head"><div><div className="eyebrow">LEARNING CURVE</div><h2>Running Brier score</h2><p>Mean squared error between stated confidence and what happened. It should fall as the system learns.</p></div></div>
          <div style={{ height: 230 }}><ResponsiveContainer><LineChart data={r.brier_series} margin={{ left: -10, right: 8, top: 8 }}><CartesianGrid stroke="#1e3048" strokeDasharray="3 3" /><XAxis dataKey="n" stroke="#6f84a0" fontSize={10} /><YAxis stroke="#6f84a0" fontSize={10} domain={[0, 'auto']} /><Tooltip contentStyle={{ background: '#0b1523', border: '1px solid #2b3e56', fontSize: 11 }} /><ReferenceLine y={0.25} stroke="#7a5a2a" strokeDasharray="4 4" label={{ value: 'coin-flip 0.25', fill: '#9a7a45', fontSize: 9, position: 'insideTopRight' }} /><Line type="monotone" dataKey="running_brier" stroke="#58b0ff" strokeWidth={2} dot={false} /></LineChart></ResponsiveContainer></div></section>
        <section className="panel"><div className="panel-head"><div><div className="eyebrow">RELIABILITY</div><h2>Is confidence honest?</h2><p>When the engine says 90%, is it right ~90% of the time?</p></div></div>
          <div className="rel">{r.calibration_bins.map(b => <div className="rel-row" key={b.range}><span className="mono">{b.range}</span><div className="rel-bars"><div className="rel-conf" style={{ width: `${b.mean_confidence * 100}%` }}><i>stated {pct(b.mean_confidence)}</i></div><div className="rel-acc" style={{ width: `${b.observed_accuracy * 100}%` }}><i>actual {pct(b.observed_accuracy)}</i></div></div><small>n={b.n}</small></div>)}</div></section>
      </div>
      {r.policy_suggestions.length > 0 && <section className="panel"><div className="panel-head"><div><div className="eyebrow">LEARNED POLICY SUGGESTIONS</div><h2>What the audit trail says to change</h2><p>Suggestions only; policy changes require human approval.</p></div></div>{r.policy_suggestions.map((s, i) => <div className="unc-row" key={i}><Lightbulb size={15} className="pos" /><span>{s}</span></div>)}</section>}
      <div className="two-col">
        <section className="panel"><div className="panel-head"><div><div className="eyebrow">PER-PATTERN CALIBRATION</div><h2>Decision patterns</h2></div></div>
          <table className="mini-table"><thead><tr><th>PATTERN</th><th>N</th><th>ACCURACY</th><th>CONF @ PRIOR 0.90</th></tr></thead><tbody>{r.patterns.map(p => <tr key={p.signature}><td className="mono">{p.signature}</td><td>{p.n}</td><td>{pct(p.observed_accuracy)}</td><td className={p['confidence_at_prior_0.90'] < r.gate_threshold ? 'neg' : ''}>{pct(p['confidence_at_prior_0.90'])}</td></tr>)}</tbody></table></section>
        <section className="panel"><div className="panel-head"><div><div className="eyebrow">ERROR ATTRIBUTION</div><h2>Where errors come from</h2></div></div>
          {Object.keys(r.error_attribution).length ? Object.entries(r.error_attribution).sort((a, b) => b[1] - a[1]).map(([k, v]) => { const max = Math.max(...Object.values(r.error_attribution)); return <div className="attr-bar" key={k}><span>{k.replaceAll('_', ' ')}</span><div><i style={{ width: `${v / max * 100}%` }} /></div><b>{v}</b></div>; }) : <Empty icon={Target} title="No errors recorded" text="Every labelled decision matched reality." />}</section>
      </div>
      <div className="two-col">
        <section className="panel"><div className="panel-head"><div><div className="eyebrow">RULE PRECISION</div><h2>Which rules are right when they fire?</h2></div></div>
          <table className="mini-table"><thead><tr><th>RULE</th><th>FIRED</th><th>CONFIRMED</th><th>OVERRIDDEN</th><th>PRECISION</th></tr></thead><tbody>{r.rules.map(x => <tr key={x.rule_id}><td className="mono">{x.rule_id}</td><td>{x.fired}</td><td>{x.confirmed}</td><td>{x.overridden}</td><td className={x.precision < .6 ? 'neg' : 'pos'}>{pct(x.precision)}</td></tr>)}</tbody></table></section>
        <section className="panel"><div className="panel-head"><div><div className="eyebrow">EXTRACTION RELIABILITY</div><h2>Learned trust per field</h2></div></div>
          <table className="mini-table"><thead><tr><th>FIELD</th><th>OK</th><th>WRONG</th><th>LEARNED TRUST</th></tr></thead><tbody>{r.fields.map(x => <tr key={x.key}><td className="mono">{x.key}</td><td>{x.ok}</td><td>{x.bad}</td><td className={x.learned_reliability < .85 ? 'neg' : ''}>{pct(x.learned_reliability)}</td></tr>)}</tbody></table></section>
      </div>
    </>}
  </>;
}
