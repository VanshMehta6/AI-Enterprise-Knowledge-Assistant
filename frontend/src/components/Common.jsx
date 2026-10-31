import SimpleMarkdown from './SimpleMarkdown'
import { Link } from 'react-router-dom'
import { native, isDesktop } from '../services/api'

export const fmtDate = (t) => (t ? new Date(t * 1000).toLocaleString() : '')
export const loc = (s) =>
  [s.page ? `page ${s.page}` : null, s.line_start ? `lines ${s.line_start}-${s.line_end}` : null].filter(Boolean).join(', ')

export function Empty({ title, hint, action }) {
  return (
    <div className="card text-center text-sm text-ink/70 dark:text-slate-300">
      <p className="font-medium">{title}</p>
      {hint && <p className="mt-1">{hint}</p>}
      {action}
    </div>
  )
}

export function ErrorBox({ error, retry }) {
  if (!error) return null
  return (
    <div role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-800">
      {error}
      {retry && <button className="btn ml-3" onClick={retry}>Retry</button>}
    </div>
  )
}

export function FileActions({ path }) {
  if (!isDesktop) return null
  return (
    <span className="flex gap-2">
      <button className="btn" onClick={() => native.openPath(path)}>Open file</button>
      <button className="btn" onClick={() => native.reveal(path)}>Show in folder</button>
    </span>
  )
}

export function SourceCard({ s, onPreview }) {
  return (
    <div className="card text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="chip mr-2">S{s.n}</span>
          <button className="font-medium underline" onClick={() => onPreview && onPreview(s.file_id)}>{s.file}</button>
          {loc(s) && <span className="ml-2 text-ink/60 dark:text-slate-400">{loc(s)}</span>}
        </div>
        <FileActions path={s.path} />
      </div>
      <p className="mt-1 break-all text-xs text-ink/60 dark:text-slate-400">{s.path}</p>
      <p className="mt-2 whitespace-pre-wrap rounded bg-paper p-2 text-xs dark:bg-slate-900">{s.excerpt}</p>
    </div>
  )
}

export { SimpleMarkdown }
