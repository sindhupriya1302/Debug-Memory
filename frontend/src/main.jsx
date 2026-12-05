import React, { useCallback, useEffect, useState } from 'react';
import ReactDOM from 'react-dom/client';
import './style.css';

const API = (import.meta.env.VITE_API_URL || '/api/v1').replace(/\/$/, '');
const runtimes = ['all', 'python', 'node', 'cpp', 'docker', 'sql'];

async function api(path, options = {}) {
  const response = await fetch(`${API}${path}`, {
    ...options,
    headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || `Request failed (${response.status})`);
  }
  return response.json();
}

function App() {
  const [incidents, setIncidents] = useState([]);
  const [runtime, setRuntime] = useState('all');
  const [selected, setSelected] = useState(null);
  const [health, setHealth] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [formOpen, setFormOpen] = useState(false);
  const [command, setCommand] = useState('');
  const [trace, setTrace] = useState('');
  const [runtimeName, setRuntimeName] = useState('python');
  const [followUp, setFollowUp] = useState('');

  const refresh = useCallback(async () => {
    try {
      const [items, status] = await Promise.all([
        api(`/incidents?limit=100${runtime === 'all' ? '' : `&runtime=${encodeURIComponent(runtime)}`}`),
        fetch('/health').then(async response => {
          if (!response.ok) throw new Error('Health check unavailable');
          return response.json();
        }),
      ]);
      setIncidents(items);
      setHealth(status);
      setError('');
    } catch (e) { setError(e.message); }
  }, [runtime]);
  useEffect(() => { refresh(); }, [refresh]);

  const submitIncident = async (event) => {
    event.preventDefault(); setBusy(true); setError('');
    try {
      const result = await api('/diagnose', { method: 'POST', body: JSON.stringify({
        command, exit_code: 1, raw_stack_trace: trace,
        environment: { os_name: navigator.platform || 'Unknown', runtime_name: runtimeName, runtime_version: 'unknown' },
        git_context: {},
      }) });
      setFormOpen(false); setCommand(''); setTrace(''); await refresh();
      await openIncident(result.incident_id);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };
  const openIncident = async (id) => {
    try { setSelected(await api(`/incidents/${id}`)); setError(''); }
    catch (e) { setError(e.message); }
  };
  const verifyFix = async (item) => {
    try { await api(`/fixes/${item.fix_id || item.incident_id}/upvote`, { method: 'POST' }); await refresh(); if (selected?.incident_id === item.incident_id) await openIncident(item.incident_id); }
    catch (e) { setError(e.message); }
  };
  const ask = async (event) => {
    event.preventDefault(); if (!selected || !followUp.trim()) return;
    setBusy(true);
    try { await api(`/sessions/${selected.incident_id}/ask`, { method: 'POST', body: JSON.stringify({ message: followUp }) }); setFollowUp(''); await openIncident(selected.incident_id); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  return <main className="shell">
    <header className="topbar"><a className="brand" href="#"><span className="brand-mark">D</span><span>Debug<span className="brand-accent">Memory</span><small>INCIDENT WORKSPACE</small></span></a>
      <div className="top-actions"><span className={`status ${health ? 'ok' : 'offline'}`}><i />{health ? 'API connected' : 'API unavailable'}</span><button className="button primary" onClick={() => setFormOpen(true)}>＋ Report incident</button></div>
    </header>
    <section className="hero"><div><div className="eyebrow">DEVELOPER KNOWLEDGE BASE</div><h1>Make the next failure<br/><em>easier to solve.</em></h1><p>Capture an error, find what worked before, and keep the debugging context in one place.</p></div><div className="hero-stat"><span className="stat-value">{incidents.length.toString().padStart(2, '0')}</span><span className="stat-label">SAVED INCIDENTS</span><span className="stat-rule"/><span className="stat-label">{health?.database || 'checking database'}</span></div></section>
    {error && <div className="notice"><span>{error}</span><button onClick={() => setError('')}>Dismiss</button></div>}
    <section className="workspace"><div className="feed-column"><div className="section-heading"><div><div className="eyebrow">YOUR DEBUG HISTORY</div><h2>Incidents <span>{incidents.length}</span></h2></div><button className="button subtle" onClick={refresh}>↻ Refresh</button></div>
      <div className="filters">{runtimes.map(r => <button key={r} onClick={() => setRuntime(r)} className={runtime === r ? 'filter active' : 'filter'}>{r}</button>)}</div>
      <div className="incident-list">{incidents.map((item, idx) => <article key={item.incident_id} className={`incident ${selected?.incident_id === item.incident_id ? 'selected' : ''}`} onClick={() => openIncident(item.incident_id)}>
        <div className="incident-index">{String(incidents.length - idx).padStart(2, '0')}</div><div className="incident-main"><div className="incident-meta"><span className="error-type">{item.error_type}</span><span className="runtime-pill">{item.runtime_name}</span>{item.is_verified && <span className="verified">✓ VERIFIED</span>}</div><div className="command">$ {item.command}</div><div className="incident-foot"><time>{new Date(item.created_at).toLocaleString()}</time><span>{item.source}</span><span>{Math.round((item.latest_fix?.confidence_score || 0) * 100)}% confidence</span></div></div><div className="incident-arrow">↗</div>
      </article>)}{incidents.length === 0 && <div className="empty"><span>⌁</span><h3>{health ? 'No incidents yet' : 'Waiting for the API'}</h3><p>{health ? 'Report a failure to get a diagnosis and start your history.' : 'Start the backend service to load your incident workspace.'}</p>{health && <button className="button primary" onClick={() => setFormOpen(true)}>Report your first incident</button>}</div>}</div>
    </div>
    <aside className="detail-column">{selected ? <><div className="detail-header"><div><div className="eyebrow">INCIDENT DETAIL</div><h2>{selected.error_type}</h2></div><button className="icon-button" onClick={() => setSelected(null)} aria-label="Close detail">×</button></div><div className="detail-command">$ {selected.command}<span>EXIT {selected.exit_code}</span></div>
      <div className="detail-section"><div className="detail-label">ROOT CAUSE <span>{Math.round((selected.latest_fix?.confidence_score || 0) * 100)}% CONFIDENCE</span></div><p>{selected.latest_fix?.root_cause || 'No diagnosis available.'}</p></div>
      <div className="detail-section"><div className="detail-label">DIAGNOSIS METHOD</div><p>{selected.diagnosis_metadata?.strategy || selected.source}{selected.diagnosis_metadata?.provider ? ` · ${selected.diagnosis_metadata.provider} / ${selected.diagnosis_metadata.model}` : ''}</p>{selected.diagnosis_metadata?.retrieved_incidents?.length > 0 && <p>Retrieved context: {selected.diagnosis_metadata.retrieved_incidents.map(item => `${item.incident_id.slice(0,8)} (${item.score})`).join(', ')}</p>}</div>
      {selected.latest_fix?.shell_commands?.length > 0 && <div className="detail-section"><div className="detail-label">SUGGESTED COMMANDS</div><pre>{selected.latest_fix.shell_commands.map(c => `$ ${c}`).join('\n')}</pre></div>}
      {selected.latest_fix?.code_changes?.length > 0 && <div className="detail-section"><div className="detail-label">CODE / CONFIG NOTES</div><pre>{selected.latest_fix.code_changes.join('\n')}</pre></div>}
      <div className="detail-section verify"><div className="detail-label">VERIFY THE FIX</div><p>{selected.latest_fix?.verification_step}</p><button className="button verify-button" onClick={() => verifyFix(selected)}>{selected.is_verified ? '✓ Verified' : '✓ Mark as working'} <span>↑ {selected.upvotes || 0}</span></button></div>
      <div className="detail-section"><div className="detail-label">RAW ERROR</div><pre className="trace">{selected.raw_stack_trace || 'No trace stored.'}</pre></div>
      <div className="detail-section"><div className="detail-label">FOLLOW-UP DEBUGGING</div>{(selected.follow_ups || []).map((turn, i) => <div className="turn" key={i}><b>You</b><p>{turn.user}</p><b>DebugMemory</b><p>{turn.agent}</p></div>)}<form className="ask-form" onSubmit={ask}><textarea value={followUp} onChange={e => setFollowUp(e.target.value)} placeholder="What did you try? What happened next?" rows="3"/><button className="button primary" disabled={busy || !followUp.trim()}>{busy ? 'Thinking…' : 'Ask follow-up →'}</button></form></div>
    </> : <div className="detail-empty"><span className="detail-glyph">↖</span><h3>Choose an incident</h3><p>Select a saved incident to inspect the diagnosis, verification step, and follow-up history.</p><div className="detail-decoration">TRACE<br/>CONTEXT<br/>RESOLUTION</div></div>}</aside></section>
    {formOpen && <div className="modal-backdrop" onClick={e => e.target === e.currentTarget && setFormOpen(false)}><form className="modal" onSubmit={submitIncident}><button type="button" className="icon-button modal-close" onClick={() => setFormOpen(false)}>×</button><div className="eyebrow">CAPTURE A FAILURE</div><h2>Report an incident</h2><p>Paste the command and error output to get a structured diagnosis.</p><label>FAILED COMMAND<input required value={command} onChange={e => setCommand(e.target.value)} placeholder="python app.py"/></label><label>RUNTIME<select value={runtimeName} onChange={e => setRuntimeName(e.target.value)}>{['python','node','cpp','docker','sql','other'].map(value => <option key={value} value={value}>{value}</option>)}</select></label><label>ERROR OUTPUT<textarea required rows="8" value={trace} onChange={e => setTrace(e.target.value)} placeholder={'Traceback (most recent call last):\n  ...'} /></label><div className="modal-actions"><button type="button" className="button subtle" onClick={() => setFormOpen(false)}>Cancel</button><button disabled={busy} className="button primary">{busy ? 'Diagnosing…' : 'Diagnose incident →'}</button></div></form></div>}
    <footer><span>DEBUGMEMORY <i>•</i> LOCAL INCIDENT WORKSPACE</span><span>{health ? `DATABASE ${health.database.toUpperCase()} · CACHE ${health.semantic_cache.toUpperCase()}` : 'CONNECTING TO SERVICE'}</span></footer>
  </main>;
}

ReactDOM.createRoot(document.getElementById('root')).render(<App/>);
