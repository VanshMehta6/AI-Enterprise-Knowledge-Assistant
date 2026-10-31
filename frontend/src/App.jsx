import { useEffect, useState } from 'react'
import { NavLink, Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import Ask from './pages/Ask'
import Meetings from './pages/Meetings'
import Files from './pages/Files'
import Home from './pages/Home'
import Search from './pages/Search'
import Settings from './pages/Settings'
import { api } from './services/api'
import { SIDEBAR_ORDER } from './navModel'

const linkCls = ({ isActive }) =>
  `rounded-md px-3 py-2 text-sm ${isActive ? 'bg-brand text-white' : 'hover:bg-brand-soft dark:hover:bg-slate-700'}`

export default function App() {
  const [dark, setDark] = useState(localStorage.getItem('theme') === 'dark')
  const [health, setHealth] = useState(null)
  const navigate = useNavigate()
  
  useEffect(() => {
    const k = (e) => {
      if ((e.ctrlKey || e.metaKey) && /^[1-6]$/.test(e.key)) { 
        e.preventDefault(); 
        navigate(SIDEBAR_ORDER[Number(e.key) - 1].to) 
      }
    }
    window.addEventListener('keydown', k); 
    return () => window.removeEventListener('keydown', k)
  }, [navigate])
  
  useEffect(() => { 
    document.documentElement.classList.toggle('dark', dark); 
    localStorage.setItem('theme', dark ? 'dark' : 'light') 
  }, [dark])
  
  useEffect(() => {
    const load = () => api.health().then(setHealth).catch(() => setHealth({ backend: 'down' }))
    load(); 
    const t = setInterval(load, 10000); 
    return () => clearInterval(t)
  }, [])
  
  const dot = (ok) => <span className={`mr-1 inline-block h-2 w-2 rounded-full ${ok ? 'bg-green-500' : 'bg-amber-500'}`} />
  
  return (
    <div className="flex h-screen">
      <aside className="flex w-56 flex-col border-r border-line bg-white p-3 dark:border-slate-700 dark:bg-slate-800">
        <h1 className="mb-4 text-sm font-semibold leading-tight">AI Knowledge Assistant</h1>
        <nav className="flex flex-1 flex-col gap-1" aria-label="Main">
          {SIDEBAR_ORDER.map((n, i) => (
            <NavLink key={n.to} to={n.to} end={n.to === '/'} title={`Ctrl/Cmd+${i + 1}`} className={linkCls}>{n.label}</NavLink>
          ))}
        </nav>
        <div className="space-y-1 text-xs text-ink/70 dark:text-slate-300" aria-live="polite">
          <div>{dot(health?.backend === 'ok')}Backend</div>
          <div>{dot(health?.ai?.running && health?.ai?.chat_ready)}Ollama model</div>
          <button className="btn mt-2 w-full" onClick={() => setDark(!dark)}>{dark ? 'Light theme' : 'Dark theme'}</button>
        </div>
      </aside>
      <main className="flex-1 overflow-auto p-6">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/files" element={<Files />} />
          <Route path="/ask" element={<Ask />} />
          <Route path="/meetings" element={<Meetings />} />
          <Route path="/search" element={<Search />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  )
}