import { readFileSync } from 'node:fs'

export interface Fixture {
  file: string
  line: number
  values: number[]
  expected: number[]
}

export function parseFile(file: string, text: string): Fixture[] {
  const rows = text.replace(/\r?\n$/, '').split(/\r?\n/)
  if (rows.length !== 19) throw new Error(`${file}: expected 19 rows, got ${rows.length}`)

  return rows.map((row, index) => {
    const line = index + 1
    const values = row.split(',').map((token, column) => {
      const value = Number(token)
      if (!/^-?\d+$/.test(token) || !Number.isSafeInteger(value)) {
        throw new Error(`${file}:${line}:${column + 1}: expected a safe integer`)
      }
      return value
    })
    return { file, line, values, expected: values.toSorted((a, b) => a - b) }
  })
}

export function loadSuite(): Fixture[] {
  return ['small', 'medium', 'large'].flatMap(size => {
    const file = `inputs_${size}.txt`
    return parseFile(file, readFileSync(new URL('../../' + file, import.meta.url), 'utf8'))
  })
}
