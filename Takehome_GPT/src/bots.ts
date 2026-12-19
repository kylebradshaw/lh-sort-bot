import { randomUUID } from 'node:crypto'
import { parse } from 'acorn'

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string, readonly field?: string) {
    super(message)
  }
}

export interface Bot {
  id: string
  name: string
  source: string
  revision: number
  createdAt: string
  updatedAt: string
}

// Return a new object on change so in-flight evaluations retain their original revision.
export function saveBot(body: unknown, current?: Bot): Bot {
  if (!body || typeof body !== 'object' || Array.isArray(body) ||
      !Object.keys(body).length || Object.keys(body).some(k => k !== 'name' && k !== 'source')) {
    throw new ApiError(422, 'invalid_body', 'Only name and source are accepted.')
  }
  const name = 'name' in body ? body.name : current?.name
  const source = 'source' in body ? body.source : current?.source
  if (typeof name !== 'string' || !name.trim() || name.trim().length > 80) {
    throw new ApiError(422, 'invalid_name', 'Provide a name of 1 to 80 characters.', 'name')
  }
  if (typeof source !== 'string' || !source.trim() || Buffer.byteLength(source) > 16_384) {
    throw new ApiError(422, 'invalid_source', 'Provide a function body up to 16 KiB.', 'source')
  }
  try {
    // Parse only. The API process never compiles or runs a submission.
    const { body } = parse(`function sort(values) {\n${source}\n}`, { ecmaVersion: 2023 })
    if (body.length !== 1 || body[0]?.type !== 'FunctionDeclaration') throw new SyntaxError()
  } catch {
    throw new ApiError(422, 'invalid_source', 'Expected a valid JavaScript function body.', 'source')
  }
  if (current && current.name === name.trim() && current.source === source) return current
  const now = new Date().toISOString()
  return {
    id: current?.id ?? randomUUID(), name: name.trim(), source,
    revision: (current?.revision ?? 0) + 1,
    createdAt: current?.createdAt ?? now, updatedAt: now
  }
}
