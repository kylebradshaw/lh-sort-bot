import assert from 'node:assert/strict'
import test, { type TestContext } from 'node:test'
import { buildApi } from '../src/api.js'
import { evaluate } from '../src/evaluation.js'

const bots = '/api/v1/bots'
const reports = '/api/v1/evaluations'
const headers = { authorization: 'Bearer test' }
const bot = { name: 'Numeric', source: 'return values.sort((a,b) => a-b)' }
const sample = [{ file: 'tiny', line: 1, values: [3, 1], expected: [1, 3] }]

function setup(t: TestContext, run = evaluate) {
  const app = buildApi('test', sample, run)
  t.after(() => app.close())
  return app
}

test('authentication and submission validation', async t => {
  assert.throws(() => buildApi('', sample), /SORT_BOT_TOKEN/)
  const app = setup(t)
  assert.equal((await app.inject({ url: bots })).statusCode, 401)
  const post = { method: 'POST', url: bots, headers } as const
  for (const payload of [{}, { ...bot, name: ' ' }, { ...bot, id: 'client' },
    { ...bot, source: 'return (' }, { ...bot, source: 'x'.repeat(16385) }]) {
    assert.equal((await app.inject({ ...post, payload })).statusCode, 422)
  }
  const json = { ...headers, 'content-type': 'application/json' }
  assert.equal((await app.inject({ ...post, headers: json, payload: '{' })).statusCode, 400)
  assert.equal((await app.inject({ ...post, payload: { ...bot, source: 'x'.repeat(70000) } })).statusCode, 413)
  assert.equal((await app.inject({ ...post, headers: { ...headers, 'content-type': 'image/png' }, payload: 'x' })).statusCode, 415)
  assert.equal((await app.inject({ ...post, headers: { ...headers, 'content-type': 'text/plain' }, payload: 'x' })).statusCode, 415)
  assert.deepEqual((await app.inject({ url: bots, headers })).json(), { items: [] })
})

test('CRUD, atomic patch, history projections and deletion', async t => {
  const app = setup(t)
  const created = await app.inject({ url: bots, method: 'POST', headers, payload: bot })
  const original = created.json()
  const url = `${bots}/${original.id}`
  assert.equal(created.headers.location, url)
  assert.equal(original.revision, 1)
  const list = await app.inject({ url: bots, headers })
  assert.equal(list.json().items[0].source, undefined)

  const patch = { url, method: 'PATCH', headers } as const
  for (const payload of [{}, { name: 'oops', source: 'return (' }, { source: null }]) {
    assert.equal((await app.inject({ ...patch, payload })).statusCode, 422)
  }
  assert.deepEqual((await app.inject({ url, headers })).json(), original)
  assert.deepEqual((await app.inject({ ...patch, payload: bot })).json(), original)

  const run = { url: url + '/evaluations', headers, method: 'POST' } as const
  assert.equal((await app.inject({ ...run, payload: {} })).statusCode, 422)
  const first = await app.inject(run)
  assert.equal(first.statusCode, 201)
  assert.equal(first.json().summary.passed, 1)
  assert.equal(first.headers.location, reports + '/' + first.json().id)
  const updated = await app.inject({ ...patch, payload: { source: 'return values' } })
  assert.equal(updated.json().revision, 2)
  assert.equal((await app.inject(run)).json().summary.failed, 1)

  assert.equal((await app.inject({ url, method: 'DELETE', headers })).statusCode, 204)
  assert.equal((await app.inject({ url, headers })).statusCode, 404)
  assert.equal((await app.inject(run)).statusCode, 404)
  const history = await app.inject({ url: reports + '?botId=' + original.id, headers })
  assert.deepEqual(history.json().items.map((item: {botRevision: number}) => item.botRevision), [2, 1])
  assert.equal(history.json().items[0].cases, undefined)
  assert.equal(history.json().items[0].source, undefined)
  assert.deepEqual((await app.inject({ url: String(first.headers.location), headers })).json(), first.json())
  assert.equal((await app.inject({ url: reports + '/missing', headers })).statusCode, 404)
  assert.deepEqual((await app.inject({ url: reports + '?botId=missing', headers })).json(), { items: [] })
})

test('only one run at a time, while reads and edits stay available', async t => {
  const started = Promise.withResolvers<void>()
  const resume = Promise.withResolvers<void>()
  const app = setup(t, async (source, suite) => {
    started.resolve()
    await resume.promise
    return evaluate(source, suite)
  })
  const created = await app.inject({ method: 'POST', url: bots, headers, payload: bot })
  const url = String(created.headers.location)
  const run = { method: 'POST', url: url + '/evaluations', headers } as const
  const active = app.inject(run).then(response => response.json())
  await started.promise
  try {
    assert.equal((await app.inject(run)).statusCode, 409)
    assert.equal((await app.inject({ url, headers })).statusCode, 200)
    await app.inject({ method: 'PATCH', url, headers, payload: { source: 'return values' } })
  } finally {
    resume.resolve()
  }
  const first = await active
  assert.equal(first.botRevision, 1)
  assert.equal(first.summary.passed, 1)
  assert.equal((await app.inject(run)).json().botRevision, 2)
})

test('orchestration failure releases the slot and leaves no partial report', async t => {
  let fail = true
  const app = setup(t, async (source, suite) => {
    if (fail) throw new Error('worker setup failed')
    return evaluate(source, suite)
  })
  t.mock.method(console, 'error', () => {})
  const created = await app.inject({ url: bots, method: 'POST', headers, payload: bot })
  const run = { url: created.headers.location + '/evaluations', method: 'POST', headers } as const
  const failed = await app.inject(run)
  assert.equal(failed.statusCode, 500)
  assert.equal(failed.json().error.code, 'internal_error')
  assert.deepEqual((await app.inject({ url: reports, headers })).json(), { items: [] })
  fail = false
  assert.equal((await app.inject(run)).statusCode, 201)
})

test('the local store limits active bots and evicts the oldest reports', async t => {
  const app = setup(t, () => evaluate('', []))
  const post = { method: 'POST', url: bots, headers, payload: bot } as const
  const created = await app.inject(post)
  assert.equal(created.headers['cache-control'], 'no-store')
  for (let i = 1; i < 100; i++) assert.equal((await app.inject(post)).statusCode, 201)
  assert.equal((await app.inject(post)).statusCode, 409)
  const run = { url: created.headers.location + '/evaluations', method: 'POST', headers } as const
  const first = await app.inject(run)
  for (let i = 0; i < 100; i++) assert.equal((await app.inject(run)).statusCode, 201)
  assert.equal((await app.inject({ url: String(first.headers.location), headers })).statusCode, 404)
  assert.equal((await app.inject({ url: reports, headers })).json().items.length, 100)
})
