import assert from 'node:assert/strict'
import test from 'node:test'
import { buildApi } from '../src/api.js'
import { loadSuite } from '../src/suite.js'

test('all supplied files, three revisions, no mutation between evaluations', async t => {
  const suite = loadSuite()
  assert.equal(suite.length, 57)
  assert.equal(suite.reduce((sum, f) => sum + f.values.length, 0), 2_453_100)
  const app = buildApi('test', suite)
  t.after(() => app.close())
  const headers = { authorization: 'Bearer test' }
  const created = await app.inject({
    method: 'POST', url: '/api/v1/bots', headers,
    payload: { name: 'Numeric', source: 'return values.sort((a,b) => a-b)' }
  })
  assert.equal(created.statusCode, 201)
  const url = String(created.headers.location)
  const examples = [
    { passed: 57, source: '' },
    { passed: 13, source: 'return values.sort()' },
    { passed: 9, source: 'return values' }
  ]
  for (const [i, { source, passed }] of examples.entries()) {
    if (source) {
      const patch = await app.inject({ method: 'PATCH', url, headers, payload: { source } })
      assert.equal(patch.statusCode, 200)
    }
    const response = await app.inject({ method: 'POST', url: url + '/evaluations', headers })
    assert.equal(response.statusCode, 201)
    const { summary, cases, botRevision } = response.json()
    assert.equal(botRevision, i + 1)
    assert.equal(cases.length, 57)
    assert.equal(summary.passed, passed)
    assert.equal(summary.failed, 57 - passed)
    assert.equal(summary.skipped, 0)
    if (passed === 57) assert.ok(summary.totalSolveMs > 0)
    else assert.equal(summary.totalSolveMs, null)
    assert.equal(cases[44].file, 'inputs_large.txt')
    assert.equal(cases[44].line, 7)
    assert.equal(cases[44].length, 500_000)
    assert.equal(typeof cases[44].solveMs, 'number')
  }
})
