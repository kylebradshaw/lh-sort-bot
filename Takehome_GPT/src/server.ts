import { buildApi } from './api.js'
import { loadSuite } from './suite.js'

try {
  const token = process.env.SORT_BOT_TOKEN
  if (!token || !/^[a-f0-9]{64}$/i.test(token)) {
    throw new Error('Set SORT_BOT_TOKEN to 32 random bytes encoded as 64 hex characters.')
  }
  const suite = loadSuite()
  const app = buildApi(token, suite)
  const address = await app.listen({ host: '127.0.0.1', port: 3000 })
  console.log(`Loaded ${suite.length} cases. Listening at ${address}/api/v1`)
} catch (error) {
  console.error(error instanceof Error ? error.message : error)
  process.exitCode = 1
}
