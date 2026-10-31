import { useEffect, useState } from 'react'
import { api } from '../services/api'
import { FileActions, loc, fmtDate } from './Common'

export default function Preview({ id, q, onClose }) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState(null)
  useEffect(() => { setD(null); setErr(null); api.preview(id, q).then(setD).catch((e) => setErr(e.message)) }, [id, q])
  return (
    <aside className="w-96 shrink-0 overflow-auto border-l border-line bg-white p-4 text-sm dark:border-slate-700 dark:bg-slate-800" aria-label="Evidence panel">
      <div className="mb-2 flex justify-between"><b>Evidence / preview</b><button className="btn" onClick={onClose}>Close</button></div>
      {err && <p className="text-red-700 dark:text-red-300">{err}</p>}
      {d && (
        <>
          <p className="font-medium">{d.file.name}</p>
          <p className="break-all text-xs text-ink/60 dark:text-slate-400">{d.file.path}</p>
          <p className="text-xs">Modified {fmtDate(d.file.mtime)} · status {d.file.status}</p>
          {!d.exists_on_disk && <p className="mt-1 text-amber-700 dark:text-amber-300">The original file is no longer at this path. Rescan to refresh the index.</p>}
          <div className="my-2 flex gap-2"><FileActions path={d.file.path} /><button className="btn" onClick={() => api.bookmark(id)}>Bookmark</button></div>
          {d.chunks.map((c) => (
            <div key={c.chunk_id} className="mb-2 rounded bg-paper p-2 dark:bg-slate-900">
              <div className="text-xs text-ink/60 dark:text-slate-400">{loc(c) || 'excerpt'}{c.section ? ` · ${c.section}` : ''}</div>
              <p className="whitespace-pre-wrap text-xs">{c.text}</p>
            </div>
          ))}
        </>
      )}
    </aside>
  )
}
