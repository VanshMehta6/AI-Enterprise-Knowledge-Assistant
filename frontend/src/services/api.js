// Desktop bridge (set by Electron preload). No login: the token is an internal per-launch secret.
const bridge = window.desktopApp || {}
export const isDesktop = !!bridge.isDesktop
const BASE = bridge.apiBase || 'http://127.0.0.1:8765'

async function req(method, path, body, signal) {
  let res
  try {
    res = await fetch(BASE + path, {
      method,
      headers: { 'Content-Type': 'application/json', 'X-KH-Token': bridge.token || '' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
      cache: 'no-store'
    })
  } catch (e) {
    if (e?.name === 'AbortError') throw e
    throw new Error('Cannot reach the app\'s local service. It may still be starting; wait a few seconds and try again.')
  }
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Request failed (' + res.status + ')')
  return data
}

export const api = {
  health: () => req('GET', '/api/health'),
  folders: () => req('GET', '/api/folders'),
  addFolder: (path) => req('POST', '/api/folders', { path }),
  removeFolder: (id) => req('DELETE', `/api/folders/${id}`),
  rescan: (id, force = false) => req('POST', `/api/folders/${id}/rescan?force=${force}`),
  pause: () => req('POST', '/api/index/pause'),
  resume: () => req('POST', '/api/index/resume'),
  cancel: () => req('POST', '/api/index/cancel'),
  clearAll: () => req('POST', '/api/index/clear-all'),
  indexStatus: () => req('GET', '/api/index/status'),
  embedPending: () => req('POST', '/api/index/embed-pending'),
  files: (p = {}) => req('GET', '/api/files?' + new URLSearchParams(p)),
  preview: (id, q) => req('GET', `/api/files/${id}/preview` + (q ? `?q=${encodeURIComponent(q)}` : '')),
  bookmark: (id) => req('POST', `/api/files/${id}/bookmark`),
  recent: () => req('GET', '/api/recent'),
  search: (b) => req('POST', '/api/search', b),
  ask: (question, signal) => req('POST', '/api/ask', { question }, signal),
  transcribeMeeting: async (file, language = 'auto') => {
    const form = new FormData()
    form.append('file', file)
    form.append('language', language)
    const res = await fetch(BASE + '/api/meetings/transcribe', {
      method: 'POST', headers: { 'X-KH-Token': bridge.token || '' }, body: form, cache: 'no-store'
    })
    const data = await res.json().catch(() => ({}))
    if (!res.ok) throw new Error(data.detail || `Transcription failed (${res.status})`)
    return data
  },
  history: () => req('GET', '/api/history'),
  clearHistory: () => req('DELETE', '/api/history'),
  expert: () => req('GET', '/api/expert'),
  putRule: (r) => req('PUT', '/api/expert/rules', r),
  delRule: (id) => req('DELETE', `/api/expert/rules/${encodeURIComponent(id)}`),
  putFact: (f) => req('PUT', '/api/expert/facts', f),
  delFact: (k) => req('DELETE', `/api/expert/facts/${encodeURIComponent(k)}`),
  forward: () => req('POST', '/api/expert/forward'),
  backward: (g) => req('POST', '/api/expert/backward', g),
  settings: () => req('GET', '/api/settings'),
  putSettings: (s) => req('PUT', '/api/settings', s),
  ollamaStatus: () => req('GET', '/api/ollama/status'),
  setModel: (model) => req('PUT', '/api/ollama/model', { model }),
  backup: () => req('POST', '/api/backup'),
  restore: (path) => req('POST', '/api/backup/restore', { path }),
  wipe: (confirm) => req('POST', '/api/data/wipe', { confirm }),
  logs: () => req('GET', '/api/logs'),
}

export const native = {
  pickFolder: () => (bridge.pickFolder ? bridge.pickFolder() : Promise.resolve(null)),
  openPath: (p) => bridge.openPath && bridge.openPath(p),
  reveal: (p) => bridge.reveal && bridge.reveal(p),
}