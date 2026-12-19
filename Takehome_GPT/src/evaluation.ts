import { runCase, type Execution } from './runner.js'
import type { Fixture } from './suite.js'

type Outcome = 'passed' | 'wrong_answer' | 'invalid_output' | 'runtime_error' | 'timeout' | 'skipped'

interface CaseResult {
  file: string
  line: number
  length: number
  outcome: Outcome
  solveMs: number | null
}

export function checkAnswer(output: unknown, expected: number[]): Outcome {
  if (!Array.isArray(output)) return 'invalid_output'
  let equal = output.length === expected.length
  for (let i = 0; i < output.length; i++) {
    // Array.every would skip holes.
    if (!Number.isSafeInteger(output[i])) return 'invalid_output'
    if (output[i] !== expected[i]) equal = false
  }
  return equal ? 'passed' : 'wrong_answer'
}

function milliseconds(ns: bigint) {
  return Number((ns + 500n) / 1000n) / 1000
}

export async function evaluate(
  source: string,
  suite: Fixture[],
  { execute = runCase, caseMs = 5_000, runMs = 30_000, now = () => performance.now() } = {}
) {
  const deadline = now() + runMs
  const cases: CaseResult[] = []
  let totalNs = 0n

  for (const { file, line, values, expected } of suite) {
    const key = { file, line, length: values.length }
    const remaining = deadline - now()
    if (remaining <= 0) {
      cases.push({ ...key, outcome: 'skipped', solveMs: null })
      continue
    }

    const result: Execution = await execute(source, values, Math.min(remaining, caseMs))
    if ('error' in result) {
      cases.push({ ...key, outcome: result.error, solveMs: null })
      continue
    }

    const outcome = checkAnswer(result.output, expected)
    totalNs += result.elapsedNs
    cases.push({ ...key, outcome, solveMs: milliseconds(result.elapsedNs) })
  }

  const total = cases.length
  const passed = cases.filter(c => c.outcome === 'passed').length
  const skipped = cases.filter(c => c.outcome === 'skipped').length
  const summary = {
    total, passed, failed: total - passed - skipped, skipped,
    totalSolveMs: passed === total ? milliseconds(totalNs) : null
  }
  return { summary, cases }
}
