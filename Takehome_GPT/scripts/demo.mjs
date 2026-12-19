import { randomBytes } from 'node:crypto'
import { buildApi } from '../dist/src/api.js'
import { loadSuite } from '../dist/src/suite.js'

const token = randomBytes(32).toString('hex')
const app = buildApi(token, loadSuite())
const address = await app.listen({ host: '127.0.0.1', port: 0 })

async function request(method, path, body) {
  const response = await fetch(address + '/api/v1' + path, {
    method,
    headers: {
      authorization: 'Bearer ' + token,
      ...(body && { 'content-type': 'application/json' })
    },
    body: JSON.stringify(body)
  })
  console.log(response.status, method, path)
  if (!response.ok) throw new Error(await response.text())
  if (response.status !== 204) return response.json()
}

try {
  const { id } = await request('POST', '/bots', { name: 'Sort demo', source: 'return values.sort()' })
  const path = '/bots/' + id
  const first = await request('POST', path + '/evaluations')
  console.log('Default JavaScript sort', first.summary)
  console.log('Example failure', first.cases.find(c => c.line === 5))

  await request('PATCH', path, { source: 'return values.sort((a,b) => a-b)' })
  const second = await request('POST', path + '/evaluations')
  console.log('Numeric sort', second.summary)
  const { items } = await request('GET', '/evaluations?botId=' + id)
  console.table(items.map(run => ({ revision: run.botRevision, ...run.summary })))
  await request('DELETE', path)
  const original = await request('GET', '/evaluations/' + first.id)
  console.log('Revision 1 still has', original.summary.passed, 'passes after bot deletion.')
} finally {
  await app.close()
}
