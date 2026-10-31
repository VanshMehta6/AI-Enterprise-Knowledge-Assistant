import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../services/api'
import { Empty, ErrorBox, fmtDate } from '../components/Common'

export default function Home() {
  const [o, setO] = useState(null)
  const [s, setS] = useState(null)
  const [recent, setRecent] = useState(null)
  const [err, setErr] = useState(null)
  useEffect(() => {
    api.ollamaStatus().then(setO).catch((e) => setErr(e.message))
    api.settings().then(setS).catch(() => {})
    api.recent().then(setRecent).catch(() => {})
  }, [])
  const modelText = !o ? 'Checking…' : !o.running ? 'Ollama is not running' : o.chat_ready ? 'Ready' : 'Model not installed'
  return (
    <div className="mx-auto max-w-3xl space-y-4 text-sm">
      <h2 className="text-lg font-semibold">Home</h2>
      <p>Ask questions about your own documents. Everything runs on this computer using a local Ollama model; nothing is uploaded.</p>
      <ErrorBox error={err} />
      <div className="card">
        <b>Documents</b>
        <p className="mt-1">{s ? `${s.counts.folders} folders · ${s.counts.files} files indexed` : '—'}</p>
        {s && s.counts.folders === 0 && <Empty title="No documents yet" hint="Choose a folder to start." action={<Link to="/files" className="btn-primary mt-3 inline-block">Add a folder</Link>} />}
      </div>
      <div className="card">
        <b>Recent documents</b>
        {recent?.files?.length ? (
          <ul className="mt-1 space-y-1">{recent.files.map((f) => <li key={f.id}>{f.name} <span className="text-xs text-ink/50">{fmtDate(f.indexed_at)}</span></li>)}</ul>
        ) : <p className="mt-1 text-xs">Nothing opened yet.</p>}
      </div>
      <div className="flex gap-2"><Link to="/ask" className="btn-primary">Ask a question</Link><Link to="/search" className="btn">Search documents</Link></div>
    </div>
  )
}
