import { randomUUID } from 'node:crypto'
import Fastify from 'fastify'
import { ApiError, saveBot, type Bot } from './bots.js'
import { evaluate } from './evaluation.js'
import type { Fixture } from './suite.js'

const base = '/api/v1'
type ById = { Params: { id: string } }
type Report = Awaited<ReturnType<typeof evaluate>> & {
  id: string
  botId: string
  botRevision: number
  botName: string
  suite: string
  startedAt: string
  finishedAt: string
}

export function buildApi(token: string, suite: Fixture[], run = evaluate) {
  if (!token.trim()) throw new Error('Set SORT_BOT_TOKEN before starting the server.')
  const app = Fastify({ bodyLimit: 64 * 1024, requestTimeout: 10_000 })
  const bots = new Map<string, Bot>()
  const history = new Map<string, { snapshot: Bot, report: Report }>()
  let busy = false

  function getBot(id: string) {
    const bot = bots.get(id)
    if (!bot) throw new ApiError(404, 'bot_not_found', 'Bot not found.')
    return bot
  }

  app.addHook('onRequest', async (request, reply) => {
    reply.header('Cache-Control', 'no-store')
    reply.header('X-Content-Type-Options', 'nosniff')
    if (request.headers.authorization !== `Bearer ${token}`) {
      throw new ApiError(401, 'unauthorized', 'A valid bearer token is required.')
    }
  })

  app.addHook('preValidation', async request => {
    if (request.body !== undefined && request.headers['content-type']?.split(';')[0]?.trim().toLowerCase() !== 'application/json') {
      throw new ApiError(415, 'invalid_media_type', 'Use application/json.')
    }
  })

  app.setErrorHandler((err, request, reply) => {
    if (err instanceof ApiError) {
      const { code, message, field } = err
      return reply.code(err.status).send({ error: { code, message, field } })
    }
    const status = (err as { statusCode?: number }).statusCode
    if (status === 400 || status === 413 || status === 415) {
      return reply.code(status).send({ error: { code: 'invalid_request', message: 'Check JSON, content type and body size.' } })
    }
    console.error('Internal error', request.id, err)
    return reply.code(500).send({ error: { code: 'internal_error', message: 'Request failed.' } })
  })

  app.setNotFoundHandler((_request, reply) =>
    reply.code(404).send({ error: { code: 'not_found', message: 'Route not found.' } }))

  app.post(`${base}/bots`, async (request, reply) => {
    if (bots.size >= 100) throw new ApiError(409, 'bot_limit', 'Delete a bot before adding another.')
    const bot = saveBot(request.body)
    bots.set(bot.id, bot)
    return reply.code(201).header('Location', `${base}/bots/${bot.id}`).send(bot)
  })

  app.get(`${base}/bots`, async () => ({
    items: [...bots.values()].map(({ source, ...info }) => info)
  }))

  app.get<ById>(`${base}/bots/:id`, async request => getBot(request.params.id))

  app.patch<ById>(`${base}/bots/:id`, async request => {
    const bot = saveBot(request.body, getBot(request.params.id))
    bots.set(bot.id, bot)
    return bot
  })

  app.delete<ById>(`${base}/bots/:id`, async (request, reply) => {
    const bot = getBot(request.params.id)
    bots.delete(bot.id)
    return reply.code(204).send()
  })

  app.post<ById>(`${base}/bots/:id/evaluations`, async (request, reply) => {
    const bot = getBot(request.params.id)
    if (request.body !== undefined) throw new ApiError(422, 'unexpected_body', 'Send no body.')
    if (busy) throw new ApiError(409, 'busy', 'Another evaluation is running.')
    busy = true
    try {
      const startedAt = new Date().toISOString()
      const result = await run(bot.source, suite)
      const report: Report = {
        id: randomUUID(), botId: bot.id, botRevision: bot.revision, botName: bot.name,
        suite: 'provided-v1', startedAt, finishedAt: new Date().toISOString(), ...result
      }
      history.set(report.id, { snapshot: bot, report })
      if (history.size > 100) history.delete(history.keys().next().value!)
      return reply.code(201).header('Location', `${base}/evaluations/${report.id}`).send(report)
    } finally {
      busy = false
    }
  })

  app.get<{ Querystring: { botId?: string } }>(`${base}/evaluations`, async request => {
    const { botId } = request.query
    const items = [...history.values()].reverse()
      .filter(({ report }) => botId === undefined || report.botId === botId)
      .map(({ report: { cases, ...info } }) => info)
    return { items }
  })

  app.get<ById>(`${base}/evaluations/:id`, async request => {
    const entry = history.get(request.params.id)
    if (!entry) throw new ApiError(404, 'evaluation_not_found', 'Evaluation not found.')
    return entry.report
  })

  return app
}
