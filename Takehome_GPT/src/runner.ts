import { fork } from 'node:child_process'
import { fileURLToPath } from 'node:url'

export type Execution =
  | { output: unknown, elapsedNs: bigint }
  | { error: 'runtime_error' | 'timeout' }

const worker = fileURLToPath(new URL('./worker.js', import.meta.url))
const root = fileURLToPath(new URL('../../', import.meta.url))

export function runCase(source: string, values: number[], timeoutMs: number): Promise<Execution> {
  const deadline = performance.now() + timeoutMs
  // Fixed entry point. Never place submitted text in arguments or environment variables.
  const child = fork(worker, [], {
    env: {},
    stdio: ['ignore', 'ignore', 'ignore', 'ipc'],
    serialization: 'advanced',
    execArgv: [
      '--permission', '--disallow-code-generation-from-strings', '--max-old-space-size=128',
      `--allow-fs-read=${worker}`, `--allow-fs-read=${root}node_modules`, `--allow-fs-read=${root}package.json`
    ]
  })

  return new Promise<Execution>((resolve, reject) => {
    let result: Execution | undefined
    const timer = setTimeout(() => {
      result = { error: 'timeout' }
      child.kill('SIGKILL')
    }, Math.max(0, deadline - performance.now()))

    child.once('message', (message: Execution) => {
      result = performance.now() >= deadline ? { error: 'timeout' } : message
      child.kill('SIGKILL')
    })
    child.once('error', err => {
      if (result) return
      clearTimeout(timer)
      child.kill('SIGKILL')
      reject(err)
    })
    child.once('close', () => {
      clearTimeout(timer)
      resolve(result ?? { error: 'runtime_error' })
    })
    child.send({ source, values, timeoutMs })
  })
}
