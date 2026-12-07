import React, { useMemo, useState } from 'react';

const COLS = ['Documents', 'Evidence', 'Policy checks', 'Findings', 'Decision', 'Outcome'];
const W = 150, H = 36, GX = 215, GY = 46, PAD = 28, TOP = 40;
const EDGE = { provides: '#3b5878', input_to: '#4f7fae', raises: '#ff7a88', drives: '#ff7a88', supports: '#4bbd87', weakens: '#f2bb62', lowers_confidence: '#f2bb62', blocks: '#f2bb62', gates: '#b99aff', compared_with: '#68b9ff', attributed_to: '#b99aff' };
const tone = n => n.type === 'conflict' || n.status === 'CONFLICTED' || n.status === 'FAILED' ? 'bad'
  : n.type === 'uncertainty' || n.type === 'missing' ? 'warn'
  : n.type === 'decision' ? 'main' : n.type === 'outcome' || n.type === 'attribution' ? 'out'
  : n.status === 'VERIFIED' || n.status === 'PASSED' ? 'good' : 'plain';

export default function Graph({ graph }) {
  const [hover, setHover] = useState(null);
  const layout = useMemo(() => {
    const byLayer = {};
    graph.nodes.forEach(n => (byLayer[n.layer] ||= []).push(n));
    const maxRows = Math.max(...Object.values(byLayer).map(a => a.length));
    const pos = {};
    Object.entries(byLayer).forEach(([layer, arr]) => {
      const colH = arr.length * GY, full = maxRows * GY, off = (full - colH) / 2;
      arr.forEach((n, i) => { pos[n.id] = { x: PAD + layer * GX, y: TOP + off + i * GY }; });
    });
    return { pos, height: TOP + maxRows * GY + PAD, width: PAD * 2 + 5 * GX + W, layers: Object.keys(byLayer).map(Number) };
  }, [graph]);

  const linked = useMemo(() => {
    if (!hover) return null;
    const set = new Set([hover]);
    let grew = true;
    // highlight the whole upstream and downstream chain of the hovered node
    const up = new Set([hover]), down = new Set([hover]);
    while (grew) {
      grew = false;
      graph.edges.forEach(e => {
        if (down.has(e.source) && !down.has(e.target)) { down.add(e.target); grew = true; }
        if (up.has(e.target) && !up.has(e.source)) { up.add(e.source); grew = true; }
      });
    }
    up.forEach(x => set.add(x)); down.forEach(x => set.add(x));
    return set;
  }, [hover, graph]);

  const { pos } = layout;
  const hovered = graph.nodes.find(n => n.id === hover);
  return <div className="graph-wrap">
    <div className="graph-scroll">
      <svg width={layout.width} height={layout.height} viewBox={`0 0 ${layout.width} ${layout.height}`} role="img" aria-label="Evidence graph">
        <defs>{Object.entries(EDGE).map(([k, c]) => <marker key={k} id={`arr-${k}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L8 4L0 8z" fill={c} /></marker>)}</defs>
        {layout.layers.map(l => <text key={l} x={PAD + l * GX + W / 2} y={20} textAnchor="middle" className="g-col">{COLS[l].toUpperCase()}</text>)}
        {graph.edges.map((e, i) => {
          const a = pos[e.source], b = pos[e.target]; if (!a || !b) return null;
          const x1 = a.x + W, y1 = a.y + H / 2, x2 = b.x, y2 = b.y + H / 2, dx = Math.max(40, (x2 - x1) / 2);
          const on = !linked || (linked.has(e.source) && linked.has(e.target));
          return <path key={i} d={`M${x1} ${y1} C${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`} fill="none" stroke={EDGE[e.kind] || '#47769c'} strokeWidth={on && linked ? 2.2 : 1.2} opacity={on ? (linked ? 0.95 : 0.55) : 0.07} markerEnd={`url(#arr-${e.kind})`} />;
        })}
        {graph.nodes.map(n => {
          const p = pos[n.id], t = tone(n), on = !linked || linked.has(n.id);
          return <g key={n.id} className={`g-node ${t}`} transform={`translate(${p.x},${p.y})`} opacity={on ? 1 : 0.18} onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)}>
            <rect width={W} height={H} rx="7" />
            <text x="9" y="15" className="g-title">{(n.label || '').slice(0, 21)}</text>
            <text x="9" y="28" className="g-sub">{n.type === 'evidence' ? String(n.value).slice(0, 22) : (n.sub || '').slice(0, 24)}</text>
            {n.type === 'evidence' && n.confidence != null && <text x={W - 8} y="15" textAnchor="end" className="g-conf">{Math.round(n.confidence * 100)}%</text>}
          </g>;
        })}
      </svg>
    </div>
    <div className="graph-detail">{hovered ? <><b>{hovered.label}</b> <span className="mini-tag">{hovered.type}</span> {hovered.detail || hovered.value || hovered.sub}{hovered.sha256 && <code> sha256 {hovered.sha256.slice(0, 16)}…</code>}</> : 'Hover a node to trace everything upstream (evidence) and downstream (decision) of it.'}</div>
    <div className="graph-legend">
      <span><i style={{ background: '#4bbd87' }} /> verified / passed</span><span><i style={{ background: '#ff7a88' }} /> conflict / failed</span>
      <span><i style={{ background: '#f2bb62' }} /> uncertainty / missing</span><span><i style={{ background: '#68b9ff' }} /> decision / outcome</span><span><i style={{ background: '#b99aff' }} /> gate / attribution</span>
    </div>
  </div>;
}
