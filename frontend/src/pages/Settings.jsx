import { useCallback, useEffect, useState } from 'react'
import { api, native } from '../services/api'
import { ErrorBox } from '../components/Common'

export default function Settings() {
  const [s, setS] = useState(null)
  const [o, setO] = useState(null)
  const [err, setErr] = useState(null)
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)
  const [ex, setEx] = useState('')
  const [restorePath, setRestorePath] = useState('')
  const [wipeText, setWipeText] = useState('')
  const [emb, setEmb] = useState(null)

  const loadSettings = useCallback(() => api.settings().then((x) => { setS(x); setEx(x.excludes.join('\n')) }).catch((e) => setErr(e.message)), [])
  const checkOllama = useCallback(() => { setBusy(true); return api.ollamaStatus().then(setO).catch((e) => setErr(e.message)).finally(() => setBusy(false)) }, [])
  useEffect(() => { loadSettings(); checkOllama() }, [loadSettings, checkOllama])
  useEffect(() => {
    if (emb?.state !== 'running') return undefined
    const t = setInterval(() => api.indexStatus().then((st) => {
      if (st.embedding) setEmb({ state: 'running', st: st.embedding })
      else { setEmb({ state: 'done', st }); loadSettings(); checkOllama() }
    }).catch(() => {}), 1500)
    return () => clearInterval(t)
  }, [emb?.state, loadSettings, checkOllama])

  const act = (fn, ok) => async () => { setErr(null); setMsg(null); try { const r = await fn(); if (ok) setMsg(typeof ok === 'function' ? ok(r) : ok) } catch (e) { setErr(e.message) } }

  if (!s) return <div className="mx-auto max-w-3xl text-sm"><ErrorBox error={err} />{!err && 'Loading…'}</div>
  const installed = o?.chat_candidates || (o?.installed || []).filter(m => !/embed|bge|e5-|nomic-embed|snowflake-arctic-embed/i.test(m))
  return (
    <div className="mx-auto max-w-3xl space-y-4 text-sm">
      <h2 className="text-lg font-semibold">Settings</h2>
      <ErrorBox error={err} />
      {msg && <p role="status" className="rounded-md border border-line bg-white p-2 text-xs dark:border-slate-700 dark:bg-slate-800">{msg}</p>}

      <div className="card">
        <b>Ollama (local AI runtime)</b>
        <p className="mt-1">
          {!o ? 'Checking…' : !o.running ? 'Ollama is not running or not installed.' : `Ollama is running at ${o.host}.`}
          {o?.running && <> Selected chat model <b>{o.chat_model}</b>: {o.chat_ready ? 'installed and available' : 'NOT installed'}.</>}
        </p>
        {o?.error && !o.running && <p className="mt-1 text-xs text-amber-800 dark:text-amber-300">{o.error}</p>}
        {o?.diagnosis && <p className="mt-1 text-xs text-amber-800 dark:text-amber-300">{o.diagnosis}</p>}
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button className="btn" onClick={checkOllama} disabled={busy}>{busy ? 'Checking…' : 'Check Ollama / refresh models'}</button>
          <select className="field w-auto" aria-label="Installed models" disabled={!o?.running || installed.length === 0}
            value={installed.includes(o?.chat_model) ? o.chat_model : ''}
            onChange={(e) => { const v = e.target.value; act(async () => setO(await api.setModel(v)), 'Model selected.')() }}>
            <option value="" disabled>{installed.length ? 'Choose an installed model' : 'No models installed'}</option>
            {installed.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </div>
        {o && (!o.running || !o.chat_ready) && (
          <div className="mt-3 rounded bg-amber-50 p-2 text-xs text-amber-900">
            <p className="font-medium">One-time setup (the app never downloads models for you):</p>
            <ol className="ml-4 list-decimal">{o.setup.map((x, i) => <li key={i}>{x.replace(/^\d+\.\s*/, '')}</li>)}</ol>
            <p className="mt-1">Until then, answers use the basic extractive mode (sentences copied from your documents).</p>
          </div>
        )}
        <p className="mt-2 text-xs">Recommended: {o?.recommended?.map((r) => `${r.model} — ${r.note}`).join(' · ')}</p>
        <label className="mt-2 block text-xs">Answer mode
          <select className="field mt-1 w-auto" value={s.answer_mode} onChange={(e) => { const v = e.target.value; act(async () => { setS(await api.putSettings({ answer_mode: v })); checkOllama() }, 'Answer mode saved.')() }}>
            <option value="llm">Ollama model (falls back to extractive if unavailable)</option>
            <option value="extractive">Basic extractive only (no model)</option>
          </select>
        </label>
        <p className="mt-2 text-xs">Semantic search: {o?.embed_ready ? `ready (${o.embed_model})` : `optional embedding model ${o?.embed_model || 'bge-m3'} not installed; keyword search is used`}.</p>
        <button className="btn mt-1" disabled={emb?.state === 'running' || !o?.embed_ready} onClick={act(async () => { await api.embedPending(); setEmb({ state: 'running', st: { done: 0, total: 0 } }) })}>Update semantic index</button>
        {emb && <p role="status" className="mt-1 text-xs">{emb.state === 'running' ? `Updating… ${emb.st.done}/${emb.st.total}` : 'Semantic index update finished.'}</p>}
      </div>

      <div className="card">
        <b>Storage (this computer only)</b>
        <ul className="mt-1 space-y-1 text-xs">
          {Object.entries(s.paths).map(([k, v]) => <li key={k}><span className="inline-block w-20 capitalize">{k}</span><code>{v}</code> <button className="underline" onClick={() => native.reveal(v)}>Show</button></li>)}
        </ul>
        <p className="mt-1">{s.counts.folders} folders · {s.counts.files} files · {s.counts.chunks} indexed passages</p>
      </div>

      <div className="card space-y-2"><b>Excluded folders / files (one per line)</b>
        <textarea className="field h-24" value={ex} onChange={(e) => setEx(e.target.value)} aria-label="Excluded names" />
        <button className="btn" onClick={act(async () => setS(await api.putSettings({ excludes: ex.split('\n').map((x) => x.trim()).filter(Boolean) })), 'Saved. Applies from the next rescan.')}>Save exclusions</button></div>

      <div className="card space-y-3"><b>Data management</b>
        <div>
          <button className="btn" onClick={act(api.backup, (r) => `Backup saved to ${r.path}`)}>Create backup</button>
          <div className="mt-2 flex gap-2">
            <input className="field flex-1" placeholder="Path of a backup .zip to restore" value={restorePath} onChange={(e) => setRestorePath(e.target.value)} aria-label="Backup path" />
            <button className="btn" disabled={!restorePath.trim()} onClick={() => window.confirm('Restoring replaces your current index, rules and history. Continue?') && act(async () => { const r = await api.restore(restorePath.trim()); await loadSettings(); return r }, (r) => `Restored (${r.files} files). ${r.note}`)()}>Restore</button>
          </div>
        </div>
        <div className="space-x-2">
          <button className="btn" onClick={() => window.confirm('Clear question history?') && act(api.clearHistory, 'History cleared.')()}>Clear history</button>
          <button className="btn" onClick={() => window.confirm('Clear the document index? Your original files are NOT deleted; you can re-add folders.') && act(async () => { await api.clearAll(); await loadSettings() }, 'Index cleared.')()}>Clear document index</button>
        </div>
        <div>
          <p className="text-xs">Delete ALL app data (index, rules, facts, history, settings). Original documents are never deleted. Type DELETE to enable.</p>
          <div className="mt-1 flex gap-2">
            <input className="field w-32" value={wipeText} onChange={(e) => setWipeText(e.target.value)} aria-label="Type DELETE" />
            <button className="btn" disabled={wipeText !== 'DELETE'} onClick={act(async () => { await api.wipe(wipeText); setWipeText(''); await loadSettings() }, 'All app data deleted.')}>Delete app data</button>
          </div>
        </div>
      </div>
    </div>
  )
}
