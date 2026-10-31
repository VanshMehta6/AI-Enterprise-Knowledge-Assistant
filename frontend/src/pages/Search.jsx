import { useState } from 'react'
import { api } from '../services/api'
import { Empty, ErrorBox } from '../components/Common'

export default function Search() {
  const [q, setQ] = useState('')
  const [res, setRes] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const run = async (e) => {
    e.preventDefault()
    if (!q.trim()) return
    setBusy(true); setErr(null)
    try { setRes(await api.search({ query: q })) } catch (x) { setErr(x.message); setRes(null) } finally { setBusy(false) }
  }
  return (
    <div className="mx-auto max-w-3xl space-y-4 text-sm">
      <h2 className="text-lg font-semibold">Search</h2>
      <p className="text-xs">Keyword search over your indexed documents (plus semantic matches when the optional embedding model is installed). Works even when Ollama is not running.</p>
      <form onSubmit={run} className="flex gap-2">
        <input className="field flex-1" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search file names and contents" aria-label="Search" />
        <button className="btn-primary" disabled={busy}>{busy ? 'Searching…' : 'Search'}</button>
      </form>
      <ErrorBox error={err} />
      {res && res.length === 0 && <Empty title="No matches" hint="Try different words, or check that the folder is indexed in Documents." />}
      {res?.map((r) => (
        <div key={r.file.id} className="card">
          <div className="font-medium">{r.file.name}</div>
          <div className="text-xs text-ink/60 dark:text-slate-400">{r.file.path} · {r.why.join(', ')}</div>
          {r.snippets.slice(0, 3).map((sn, i) => (
            <p key={i} className="mt-1 border-l-2 border-line pl-2 text-xs">
              {typeof sn === 'string' ? sn : sn.text}
              {typeof sn !== 'string' && (sn.page || sn.line_start) ? <span className="text-ink/50"> ({sn.page ? `page ${sn.page}` : `line ${sn.line_start}`})</span> : null}
            </p>
          ))}
        </div>
      ))}
    </div>
  )
}
