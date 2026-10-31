import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, native, isDesktop } from '../services/api'
import { Empty, ErrorBox, fmtDate } from '../components/Common'
import Preview from '../components/Preview'

export default function Files() {
  const navigate = useNavigate()
  const [folders, setFolders] = useState([])
  const [files, setFiles] = useState([])
  const [st, setSt] = useState({})
  const [filter, setFilter] = useState({ q: '', status: '', sort: 'name' })
  const [err, setErr] = useState(null)
  const [prev, setPrev] = useState(null)

  const load = useCallback(() => {
    api.folders().then(setFolders).catch((e) => setErr(e.message))
    api.files(Object.fromEntries(Object.entries(filter).filter(([, v]) => v))).then(setFiles).catch((e) => setErr(e.message))
  }, [filter])

  useEffect(() => { load() }, [load])

  useEffect(() => {
    const t = setInterval(() => { 
      api.indexStatus().then((s) => { 
        setSt(s); 
        if (s.state === 'running') load() 
      }).catch(() => {}) 
    }, 1500)
    return () => clearInterval(t)
  }, [load])

  const add = async () => {
    setErr(null)
    const p = isDesktop ? await native.pickFolder() : window.prompt('Folder path (the native picker is available in the desktop app):')
    if (p) try { await api.addFolder(p); load() } catch (e) { setErr(e.message) }
  }

  const act = (fn) => async () => { 
    try { await fn(); load() } catch (e) { setErr(e.message) } 
  }

  const stopIndexing = async () => {
    try {
      setSt({ ...st, state: 'idle' });
      await api.cancel();
      load();
    } catch (e) { setErr(e.message) }
  }

  const removeFolder = async (id) => {
    if (!window.confirm("Remove this folder and its indexed files? (Original files on your disk will NOT be deleted.)")) return;
    setFolders(folders.filter(f => f.id !== id));
    try {
      await api.removeFolder(id)
      load()
    } catch (e) { setErr(e.message); load() }
  }

  const clearAll = async () => {
    if (!window.confirm("WARNING: This will wipe the entire search index and remove all folders. Your original files on your hard drive will NOT be deleted. Proceed?")) return;
    setFolders([]); 
    setFiles([]);   
    setSt({});      
    try {
      await api.clearAll()
      load()
    } catch (e) { setErr(e.message); load() }
  }

  const pct = st.total ? Math.round((st.done / st.total) * 100) : 0

  return (
    <div className="flex h-full gap-4">
      <div className="flex-1 space-y-4 overflow-auto">
        <div className="flex items-center gap-2">
          <h2 className="text-lg font-semibold">Documents</h2>
          <button className="btn-primary" onClick={add}>Add folder</button>
          <span className="text-xs text-ink/60 dark:text-slate-400">PDF · Word · PowerPoint · Excel · TXT · images (OCR) · text files</span>
          {st.state === 'running' && <button className="btn" onClick={act(api.pause)}>Pause</button>}
          {st.state === 'paused' && <button className="btn" onClick={act(api.resume)}>Resume</button>}
          {(st.state === 'running' || st.state === 'paused') && <button className="btn" onClick={stopIndexing}>Stop</button>}
          <button className="btn text-red-600 border-red-200 hover:bg-red-50 ml-auto" onClick={clearAll}>Clear All Data</button>
        </div>

        <ErrorBox error={err} retry={load} />

        {(st.state === 'running' || st.state === 'paused') && (
          <div className="card text-sm" role="status">
            <div>Indexing ({st.state}) {st.done}/{st.total} · indexed {st.indexed} · skipped {st.skipped} · failed {st.failed}</div>
            <div className="mt-1 h-2 rounded bg-line"><div className="h-2 rounded bg-brand" style={{ width: pct + '%' }} /></div>
            <div className="mt-1 break-all text-xs">{st.current}</div>
          </div>
        )}

        {st.errors?.length > 0 && <details className="card text-xs"><summary>{st.errors.length} recent indexing errors</summary>{st.errors.map((e, i) => <div key={i}>{e}</div>)}</details>}
        
        {folders.length === 0 && <Empty title="No folders selected" hint="Only folders you add here are ever scanned. Original files are never modified." />}
        
        {folders.map((f) => (
          <div key={f.id} className="card text-sm">
            <div className="break-all font-medium">{f.path}</div>
            <div className="text-xs">indexed {f.indexed} · skipped/duplicate {f.skipped} · failed {f.failed} · last scan {fmtDate(f.last_scan)}</div>
            <div className="mt-2 flex gap-2">
              <button className="btn" onClick={act(() => api.rescan(f.id))}>Rescan</button>
              <button className="btn" onClick={act(() => api.rescan(f.id, true))}>Reindex</button>
              <button className="btn" onClick={() => removeFolder(f.id)}>Remove from index</button>
            </div>
          </div>
        ))}

        <div className="flex flex-wrap gap-2 text-sm">
          <input className="field w-64" placeholder="Filter by filename" value={filter.q} onChange={(e) => setFilter({ ...filter, q: e.target.value })} />
          <select className="field w-auto" value={filter.status} onChange={(e) => setFilter({ ...filter, status: e.target.value })}>
            <option value="">All statuses</option><option>indexed</option><option>failed</option><option>skipped</option><option>duplicate</option>
          </select>
          <select className="field w-auto" value={filter.sort} onChange={(e) => setFilter({ ...filter, sort: e.target.value })}>
            <option value="name">Name</option><option value="date">Newest</option><option value="size">Size</option>
          </select>
        </div>

        {folders.length > 0 && files.length === 0 && <Empty title="No files to show" hint={st.state === 'running' ? 'Indexing is in progress — files appear as they are processed.' : 'Nothing matches this filter, or no readable files were found.'} />}
        
        <table className="w-full text-left text-xs">
          <thead>
            <tr>
              <th>Name</th>
              <th>Status</th>
              <th>Chunks</th>
              <th>Modified</th>
              <th>Note</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {files.map((f) => (
              <tr key={f.id} className="border-t border-line dark:border-slate-700">
                <td>
                  <button className="underline" onClick={() => setPrev(f.id)}>{f.name}</button>
                </td>
                <td>{f.status}</td>
                <td>{f.chunk_count}</td>
                <td>{fmtDate(f.mtime)}</td>
                <td className="text-amber-700 dark:text-amber-300">{f.error}</td>
                <td>
                  <button 
                    onClick={() => navigate(`/ask?file=${encodeURIComponent(f.name)}`)}
                    className="text-brand hover:underline font-medium"
                  >
                    Summarize / Ask
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {prev && <Preview id={prev} onClose={() => setPrev(null)} />}
    </div>
  )
}