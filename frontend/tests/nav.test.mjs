import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { SIDEBAR_ORDER } from '../src/navModel.js'

test('sidebar has exactly the six desktop destinations in order', () => {
  assert.deepEqual(SIDEBAR_ORDER.map((n) => n.label), ['Home', 'Documents', 'Ask Assistant', 'Meetings', 'Search', 'Settings'])
})
test('no removed pages are routed', () => {
  const app = readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8')
  for (const gone of ['Codebase', 'login', 'signup', 'AI Lab', 'Train']) assert.ok(!app.includes(gone), gone)
  for (const to of SIDEBAR_ORDER.map((n) => n.to)) assert.ok(app.includes(`path="${to}"`), to)
})
test('frontend never references cloud AI hosts', () => {
  const api = readFileSync(new URL('../src/services/api.js', import.meta.url), 'utf8')
  assert.ok(!/openai|gemini|googleapis|https?:\/\/(?!127\.0\.0\.1)/i.test(api.replace(/https?:\/\/127\.0\.0\.1/g, '')))
})
