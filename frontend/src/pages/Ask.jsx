import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../services/api'
import { Empty, ErrorBox, SimpleMarkdown, SourceCard } from '../components/Common'
import Preview from '../components/Preview'

export default function Ask() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [q, setQ] = useState('')
  
  const [sessions, setSessions] = useState(() => {
    try {
      const saved = localStorage.getItem('kh_chat_sessions')
      return saved ? JSON.parse(saved) : []
    } catch { return [] }
  })
  
  const [activeId, setActiveId] = useState(() => {
    const saved = localStorage.getItem('kh_chat_sessions')
    if (saved) {
      const parsed = JSON.parse(saved)
      return parsed.length > 0 ? parsed[0].id : null
    }
    return null
  })

  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const [recent, setRecent] = useState(null)
  const [folders, setFolders] = useState(null)
  const [prev, setPrev] = useState(null)
  const ref = useRef(null)
  const abortRef = useRef(null)
  const [secs, setSecs] = useState(0)

  // Handle ?file=... URL parameter
  useEffect(() => {
    const fileParam = searchParams.get('file')
    if (fileParam) {
      setQ(`Summarize ${fileParam}`)
      setSearchParams({}) // Clear the URL so it doesn't re-trigger
      setTimeout(() => ref.current?.focus(), 100)
    }
  }, [searchParams, setSearchParams])

  // Save sessions to local storage
  useEffect(() => {
    localStorage.setItem('kh_chat_sessions', JSON.stringify(sessions))
  }, [sessions])

  const activeSession = sessions.find(s => s.id === activeId)
  const turns = activeSession ? activeSession.turns : []

  useEffect(() => {
    if (!busy) return
    setSecs(0); const t = setInterval(() => setSecs((x) => x + 1), 1000)
    return () => clearInterval(t)
  }, [busy])
  
  useEffect(() => () => abortRef.current?.abort(), [])
  
  useEffect(() => { 
    api.recent().then(setRecent).catch(() => {}); 
    api.folders().then(setFolders).catch(() => {}); 
    ref.current?.focus() 
  }, [])
  
  useEffect(() => {
    const k = (e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'k') { e.preventDefault(); ref.current?.focus() } }
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k)
  }, [])

  const createNewChat = () => {
    const newId = Date.now().toString()
    const newSession = { id: newId, title: 'New Chat', turns: [] }
    setSessions([newSession, ...sessions])
    setActiveId(newId)
  }

  const deleteChat = (e, id) => {
    e.stopPropagation()
    if (!window.confirm("Delete this chat?")) return
    const updated = sessions.filter(s => s.id !== id)
    setSessions(updated)
    if (activeId === id) {
      setActiveId(updated.length > 0 ? updated[0].id : null)
    }
  }

  const send = async (text) => {
    const question = (text ?? q).trim(); if (!question || busy) return
    
    let currentId = activeId
    let currentSessions = [...sessions]
    if (!currentId) {
      currentId = Date.now().toString()
      currentSessions = [{ id: currentId, title: question.slice(0, 30) + '...', turns: [] }, ...sessions]
      setSessions(currentSessions)
      setActiveId(currentId)
    }

    setBusy(true); setErr(null); setQ('')
    const ctl = new AbortController(); abortRef.current = ctl
    try {
      const r = await api.ask(question, ctl.signal)
      
      setSessions(prev => prev.map(s => {
        if (s.id === currentId) {
          const newTitle = s.turns.length === 0 ? question.slice(0, 30) + (question.length > 30 ? '...' : '') : s.title
          return { ...s, title: newTitle, turns: [...s.turns, { question, r }] }
        }
        return s
      }))
      api.recent().then(setRecent).catch(() => {})
    } catch (e) {
      if (e.name === 'AbortError') { setQ(question) } else { setErr(e.message); setQ(question) }
    } finally { setBusy(false); abortRef.current = null }
  }

  const downloadChat = () => {
    if (!activeSession || activeSession.turns.length === 0) return;
    
    let md = `# Chat Session: ${activeSession.title}\n\n`;
    activeSession.turns.forEach(t => {
      md += `### Question\n${t.question}\n\n`;
      md += `### Answer\n${t.r.answer}\n\n`;
      if (t.r.sources && t.r.sources.length > 0) {
        md += `**Sources:**\n`;
        t.r.sources.forEach(s => { md += `- ${s.file} (Page ${s.page || '?'})\n`; });
        md += `\n`;
      }
      md += `---\n\n`;
    });

    const blob = new Blob([md], { type: 'text/markdown' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `chat_export_${Date.now()}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="flex h-full min-h-0 gap-4">
      {/* CHAT HISTORY SIDEBAR */}
      <div className="hidden w-60 shrink-0 flex-col border-r border-line pr-3 dark:border-slate-700 md:flex">
        <button onClick={createNewChat} className="btn-primary w-full mb-4">+ New Chat</button>
        <div className="flex-1 overflow-auto space-y-1">
          {sessions.map(s => (
            <div 
              key={s.id} 
              onClick={() => setActiveId(s.id)}
              className={`group flex items-center justify-between p-2 rounded cursor-pointer text-sm ${activeId === s.id ? 'bg-brand-soft dark:bg-slate-700' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}
            >
              <span className="truncate pr-2">{s.title}</span>
              <button onClick={(e) => deleteChat(e, s.id)} className="opacity-0 group-hover:opacity-100 text-red-500 hover:text-red-700 font-bold px-1">
                ×
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* MAIN CHAT AREA */}
      <div className="mx-auto flex min-w-0 w-full max-w-4xl flex-1 flex-col">
        {turns.length > 0 && (
          <div className="mb-2 flex justify-end gap-4">
            <button onClick={downloadChat} className="text-xs text-brand hover:underline">
              Download Chat (.md)
            </button>
            <button onClick={() => { if(window.confirm("Clear this conversation?")) setSessions(sessions.map(s => s.id === activeId ? {...s, turns: []} : s)) }} className="text-xs text-red-500 hover:text-red-700 underline">
              Clear Conversation
            </button>
          </div>
        )}

        <div className="min-h-0 flex-1 space-y-5 overflow-auto px-1 pb-5">
          {turns.length === 0 && (
            folders && folders.length === 0 ? (
              <Empty title="No folders indexed yet" hint="Add a folder in Files, then ask about your documents."
                action={<Link to="/files" className="btn-primary mt-3 inline-block">Add a folder</Link>} />
            ) : (
              <div className="space-y-3">
                <Empty title="Ask about your files or search for one" hint='Try: "Summarize unit3.pptx" or "Which files mention the budget?"' />

              </div>
            )
          )}
          
          {turns.map((t, i) => <Turn key={i} t={t} onFollow={send} onPreview={setPrev} />)}
          
          {busy && <p role="status" className="text-sm">Searching your files and writing an answer… {secs}s <button type="button" className="btn ml-2" onClick={() => abortRef.current?.abort()}>Stop</button></p>}
          <ErrorBox error={err} />
        </div>
        
        <form onSubmit={(e) => { e.preventDefault(); send() }} className="sticky bottom-0 flex gap-2 border-t border-line bg-paper py-3 dark:border-slate-700 dark:bg-slate-900">
          <input ref={ref} className="field" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about your files…" aria-label="Question" />
          <button className="btn-primary" disabled={busy || !q.trim()}>Ask</button>
        </form>
      </div>
      {prev && <Preview id={prev} onClose={() => setPrev(null)} />}
    </div>
  )
}

function Turn({ t, onFollow, onPreview }) {
  const r = t?.r
  if (!r) return null
  
  const badge = { high: 'High', medium: 'Medium', low: 'Low', none: '—', 'n/a': '' }[r.retrieval || 'n/a']
  
  return (
    <div className="space-y-2">
      <p className="ml-auto w-fit max-w-xl rounded-lg bg-brand px-3 py-2 text-sm text-white">{t.question}</p>
      <div className="card">
        {r.note && <p className="mb-2 text-xs text-amber-700 dark:text-amber-300">{r.note}</p>}
        {r.mode === 'extractive' && <p className="mb-2 text-xs text-ink/60 dark:text-slate-400">Basic extractive mode: sentences copied from your documents, no AI model used.</p>}
        {r.mode === 'extractive_fallback' && <p className="mb-2 text-xs text-amber-700 dark:text-amber-300">Ollama model unavailable (see Settings). Showing a basic extractive result: sentences copied from your documents.</p>}
        {r.mode === 'llm' && <p className="mb-2 text-xs text-ink/60 dark:text-slate-400">{`Answered by local Ollama model ${r.model || ''}`}</p>}
        
        <SimpleMarkdown text={r.answer} />
        
        {r.citation_warning && <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">{r.citation_warning}</p>}
        
        {r.mode === 'llm' && <p className="mt-2 text-xs text-ink/60 dark:text-slate-400">Retrieval match: {badge} (heuristic, not a probability). Recommendations need human verification.</p>}
        
        {r.elapsed != null && <p className="mt-1 text-xs text-ink/50 dark:text-slate-400">Answered in {r.elapsed}s</p>}
      </div>

      {r.sources?.length > 0 && (
        <details className="mt-2 rounded-lg border border-line bg-white p-3 dark:border-slate-700 dark:bg-slate-800">
          <summary className="cursor-pointer text-sm font-medium text-brand hover:underline">
            View {r.sources.length} Source{r.sources.length > 1 ? 's' : ''}
          </summary>
          <div className="mt-3 space-y-2">
            {r.sources.map((s) => <SourceCard key={s.n} s={s} onPreview={onPreview} />)}
          </div>
        </details>
      )}

      {r.followups?.length > 0 && <div className="flex flex-wrap gap-2">{r.followups.map((f) => <button key={f} className="btn" onClick={() => onFollow(f)}>{f}</button>)}</div>}
    </div>
  )
}