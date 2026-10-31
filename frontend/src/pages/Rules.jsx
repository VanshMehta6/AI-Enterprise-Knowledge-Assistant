import { useCallback, useEffect, useState } from 'react'
import { api } from '../services/api'
import { ErrorBox } from '../components/Common'

const TEMPLATE = `{
  "id": "my_rule_1",
  "name": "Describe the rule",
  "source": "Policy file, section/page the rule comes from",
  "if": [
    {"fact": "service_months", "op": ">=", "value": 0}
  ],
  "then": {"fact": "service_requirement_met", "value": true}
}`
const cast = (v) => (v === 'true' ? true : v === 'false' ? false : v !== '' && !isNaN(v) ? Number(v) : v)

export default function Rules() {
  const [kb, setKb] = useState({ facts: [], rules: [] })
  const [fwd, setFwd] = useState(null)
  const [bwd, setBwd] = useState(null)
  const [err, setErr] = useState(null)
  const [rule, setRule] = useState(TEMPLATE)
  const [f, setF] = useState({ key: '', value: '', source: '' })
  const [g, setG] = useState({ fact: '', value: '' })
  const load = useCallback(() => api.expert().then(setKb).catch((e) => setErr(e.message)), [])
  useEffect(() => { load() }, [load])
  const wrap = (fn) => async () => { setErr(null); try { await fn(); await load() } catch (e) { setErr(e.message) } }
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <h2 className="text-lg font-semibold">Knowledge Rules</h2>
      <p className="text-sm">Knowledge base for the rule-based expert system. No policy values are built in: enter facts and rules taken from your own policy documents, and cite where each rule comes from.</p>
      <ErrorBox error={err} />
      <div className="grid gap-4 md:grid-cols-2">
        <div className="card space-y-2 text-sm"><b>Facts</b>
          {kb.facts.length === 0 && <p className="text-xs">No facts yet.</p>}
          {kb.facts.map((x) => <div key={x.key} className="flex justify-between"><span>{x.key} = {x.value}</span><button className="btn" onClick={wrap(() => api.delFact(x.key))}>Delete</button></div>)}
          <div className="flex gap-1"><input className="field" placeholder="fact key" value={f.key} onChange={(e) => setF({ ...f, key: e.target.value })} /><input className="field" placeholder="value" value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} />
            <button className="btn" disabled={!f.key || f.value === ''} onClick={wrap(() => api.putFact({ key: f.key, value: cast(f.value), source: f.source || 'user' }).then(() => setF({ key: '', value: '', source: '' })))}>Add</button></div></div>
        <div className="card space-y-2 text-sm"><b>Rules</b>
          {kb.rules.length === 0 && <p className="text-xs">No rules yet.</p>}
          {kb.rules.map((r) => <div key={r.id} className="text-xs"><div className="flex justify-between"><b>{r.id}</b><span><button className="btn mr-1" onClick={() => setRule(JSON.stringify(r, null, 2))}>Edit</button><button className="btn" onClick={wrap(() => api.delRule(r.id))}>Delete</button></span></div>
            IF {r.if.map((c) => `${c.fact} ${c.op || '=='} ${c.value ?? ''}`).join(' AND ')} THEN {r.then.fact} = {String(r.then.value)}<div className="text-ink/60 dark:text-slate-400">source: {r.source || 'not stated'}</div></div>)}
          <textarea className="field h-40 font-mono text-xs" value={rule} onChange={(e) => setRule(e.target.value)} aria-label="Rule JSON" />
          <button className="btn" onClick={wrap(async () => api.putRule(JSON.parse(rule)))}>Save rule</button></div>
      </div>
      <div className="card space-y-2 text-sm"><b>Forward chaining</b> <button className="btn" onClick={wrap(async () => setFwd(await api.forward()))}>Run</button>
        {fwd && <Result r={fwd} />}</div>
      <div className="card space-y-2 text-sm"><b>Backward chaining (test a goal)</b>
        <div className="flex gap-1"><input className="field" placeholder="goal fact" value={g.fact} onChange={(e) => setG({ ...g, fact: e.target.value })} /><input className="field" placeholder="value" value={g.value} onChange={(e) => setG({ ...g, value: e.target.value })} />
          <button className="btn" disabled={!g.fact} onClick={wrap(async () => setBwd(await api.backward({ fact: g.fact, value: cast(g.value) })))}>Prove</button></div>
        {bwd && <div><p>Status: <b>{bwd.status}</b>{bwd.missing?.length > 0 && <> · missing facts: {bwd.missing.join(', ')}</>}</p><pre className="max-h-72 overflow-auto rounded bg-paper p-2 text-xs dark:bg-slate-900">{JSON.stringify(bwd, null, 2)}</pre></div>}</div>
    </div>
  )
}

function Result({ r }) {
  const e = Object.entries
  return (<div className="space-y-1 text-xs">
    <p><b>Known:</b> {e(r.known_facts).map(([k, v]) => `${k}=${v}`).join(', ') || 'none'}</p>
    <p><b>Inferred:</b> {e(r.inferred_facts).map(([k, v]) => `${k}=${v}`).join(', ') || 'none'}</p>
    <p><b>Missing information:</b> {r.missing_information.join(', ') || 'none'}</p>
    {r.trace.map((t, i) => <div key={i} className="rounded bg-paper p-2 dark:bg-slate-900">Rule {t.rule} {t.result}{t.because && <> because {t.because.map((b) => `${b.cond} (actual ${JSON.stringify(b.value)})`).join('; ')} ⇒ {JSON.stringify(t.concluded)}</>} {t.note}</div>)}
    {r.unresolved_rules.map((u) => <div key={u.rule}>Unresolved {u.rule}: needs {u.missing_facts.join(', ')}</div>)}
    {r.blocked_rules.map((u) => <div key={u.rule}>Not applicable {u.rule}: failed {u.failed.join('; ')}</div>)}
  </div>)
}
