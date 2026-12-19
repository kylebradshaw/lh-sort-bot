import assert from 'node:assert/strict'
import test from 'node:test'
import { checkAnswer, evaluate } from '../src/evaluation.js'
import { parseFile } from '../src/suite.js'

const fixture = { file: 'test.txt', line: 1, values: [2, 1, 2], expected: [1, 2, 2] }

test('loader accepts CRLF, preserves line numbers and identifies bad data', () => {
  const valid = '3,-2,1\r\n'.repeat(19)
  const cases = parseFile('test.txt', valid)
  assert.deepEqual(cases[18], { file: 'test.txt', line: 19, values: [3, -2, 1], expected: [-2, 1, 3] })
  assert.throws(() => parseFile('test.txt', '1,2'), /expected 19/)
  for (const token of ['', '2.5', '1e3', 'x', '9007199254740992']) {
    assert.throws(() => parseFile('test.txt', valid.replace('-2', token)), /test.txt:1:2/)
  }
})

test('correctness requires a dense integer array with the same multiplicities', () => {
  const { expected } = fixture
  assert.equal(checkAnswer([1, 2, 2], expected), 'passed')
  for (const a of [[1, 1, 2], [1, 2], [2, 1, 2]]) {
    assert.equal(checkAnswer(a, expected), 'wrong_answer')
  }
  for (const a of [null, ['1', 2, 2], [1, , 2], [1.1], [NaN], [2 ** 53]]) {
    assert.equal(checkAnswer(a, expected), 'invalid_output')
  }
})

test('total uses unrounded worker time, independent of orchestration time', async () => {
  let clock = 0
  const result = await evaluate('', [fixture, fixture], {
    now: () => clock,
    execute: async () => {
      clock += 800
      return { output: fixture.expected, elapsedNs: 1_234_499n }
    }
  })
  assert.equal(result.cases[0]?.solveMs, 1.234)
  assert.equal(result.summary.totalSolveMs, 2.469)
})

test('run budget caps a case deadline and accounts for unstarted cases', async () => {
  let clock = 0
  const result = await evaluate('', [fixture, fixture], {
    now: () => clock, runMs: 50,
    execute: async (_source, _values, timeoutMs) => {
      assert.equal(timeoutMs, 50)
      clock += timeoutMs
      return { error: 'timeout' }
    }
  })
  assert.deepEqual(result.cases.map(c => c.outcome), ['timeout', 'skipped'])
  assert.deepEqual(result.summary, { total: 2, passed: 0, failed: 1, skipped: 1, totalSolveMs: null })
})

test('real workers isolate input, handle bad returns and stop a runaway bot', async () => {
  for (const [source, expected] of [
    ['return values.sort((a,b) => a-b)', 'passed'],
    ['return values', 'wrong_answer'],
    ['values.sort()', 'invalid_output'],
    ['return Promise.resolve(values)', 'invalid_output'],
    ['throw Error("oops")', 'runtime_error'],
    ['while(true) {}', 'timeout'],
    ['return [...values].sort((a,b) => a-b)', 'passed']
  ] as const) {
    const result = await evaluate(source, [fixture], { caseMs: expected === 'timeout' ? 150 : 5000 })
    assert.equal(result.cases[0]?.outcome, expected)
  }
  assert.deepEqual(fixture.values, [2, 1, 2])
})

test('guest lacks Node, filesystem and network APIs and cannot share state', async () => {
  const source = `
    if (typeof process !== "undefined" || typeof require !== "undefined" ||
        typeof module !== "undefined" || typeof Buffer !== "undefined" ||
        typeof fetch !== "undefined" || typeof WebSocket !== "undefined" ||
        typeof XMLHttpRequest !== "undefined" || typeof Deno !== "undefined" ||
        typeof std !== "undefined" || typeof os !== "undefined" ||
        typeof globalThis.previous !== "undefined") throw Error("unexpected capability")
    globalThis.previous = true
    return values.sort((a, b) => a - b)
  `
  const report = await evaluate(source, [fixture, fixture])
  assert.equal(report.summary.passed, 2)
})

test('oversized, nonnumeric and accessor results stay inside the guest', async () => {
  for (const source of [
    'return new Array(values.length + 1)',
    'return [1, 2, "2"]',
    'return [1, , 2]',
    'return [1, 2, {value: 2}]',
    'return Object.defineProperty(values, 0, {get() { return 1 }})'
  ]) {
    const report = await evaluate(source, [fixture])
    assert.equal(report.cases[0]?.outcome, 'invalid_output')
  }
})

test('memory-heavy and recursive bots fail without preventing the next sort', async () => {
  for (const source of ['return new ArrayBuffer(256 * 1024 * 1024)', 'function f() { return 1 + f() } return f()']) {
    const report = await evaluate(source, [fixture])
    assert.equal(report.cases[0]?.outcome, 'runtime_error')
  }
  const next = await evaluate('return values.sort((a,b) => a-b)', [fixture])
  assert.equal(next.summary.passed, 1)
})
