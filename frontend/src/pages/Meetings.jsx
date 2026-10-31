import { useState } from 'react'
import { api } from '../services/api'
import { ErrorBox } from '../components/Common'

export default function Meetings() {
  const [file, setFile] = useState(null)
  const [language, setLanguage] = useState('auto')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)

  const submit = async (e) => {
    e.preventDefault()
    if (!file || busy) return
    setBusy(true); setError(null); setResult(null)
    try { setResult(await api.transcribeMeeting(file, language)) }
    catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }

  return <div className="mx-auto max-w-4xl space-y-5">
    <header>
      <h2 className="text-xl font-semibold">Meetings</h2>
      <p className="mt-1 text-sm text-ink/70 dark:text-slate-300">Turn a meeting recording into a searchable transcript. Audio processing stays on this computer.</p>
    </header>
    <form onSubmit={submit} className="card space-y-4">
      <div>
        <label className="mb-2 block text-sm font-medium" htmlFor="meeting-file">Meeting recording</label>
        <input id="meeting-file" className="field" type="file" accept="audio/*,video/*,.mp4,.mkv,.mov,.avi,.webm" onChange={e => setFile(e.target.files?.[0] || null)} />
        <p className="mt-1 text-xs text-ink/60 dark:text-slate-400">Audio: WAV, MP3, M4A, AAC, FLAC, OGG. Video: MP4, MKV, MOV, AVI, WEBM. Max 500 MB.</p>
      </div>
      <div className="max-w-xs">
        <label className="mb-1 block text-sm font-medium" htmlFor="meeting-language">Spoken language</label>
        <select id="meeting-language" className="field" value={language} onChange={e => setLanguage(e.target.value)}>
          <option value="auto">Detect automatically</option>
          <option value="en">English</option><option value="hi">Hindi</option><option value="mr">Marathi</option>
          <option value="ta">Tamil</option><option value="te">Telugu</option><option value="gu">Gujarati</option>
          <option value="bn">Bengali</option><option value="kn">Kannada</option><option value="ml">Malayalam</option>
        </select>
      </div>
      <button className="btn-primary" disabled={!file || busy}>{busy ? 'Transcribing…' : 'Transcribe meeting'}</button>
      <ErrorBox error={error} />
    </form>
    {result && <section className="card space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h3 className="font-semibold">Transcript ready</h3><p className="text-xs text-ink/60 dark:text-slate-400">Language: {result.language || 'unknown'} · Saved as searchable document</p></div>
        <button className="btn" onClick={() => navigator.clipboard?.writeText(result.transcript)}>Copy transcript</button>
      </div>
      <p className="text-sm text-ink/70 dark:text-slate-300">{result.message}</p>
      <pre className="max-h-[55vh] overflow-auto whitespace-pre-wrap rounded-md bg-slate-50 p-4 text-sm dark:bg-slate-900">{result.transcript}</pre>
    </section>}
    <p className="text-xs text-ink/60 dark:text-slate-400">Setup: install backend requirements and set <code>KH_WHISPER_MODEL_PATH</code> to a local faster-whisper model folder. Model files are not downloaded by this app.</p>
  </div>
}
