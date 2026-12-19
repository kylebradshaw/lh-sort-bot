import { getQuickJS } from 'quickjs-emscripten'

// Capture guest intrinsics before the bot runs. Never dump arbitrary guest objects,
// exceptions, or arrays with custom serialization into the host.
const encodeResult = `
  (() => {
    const { isArray } = Array
    const { isSafeInteger } = Number
    const { hasOwn, setPrototypeOf, getOwnPropertyDescriptor } = Object
    const { stringify } = JSON
    return (output, limit) => {
      if (!isArray(output)) return "null"
      const n = output.length
      if (!isSafeInteger(n) || n < 0 || n > limit) return "null"
      const clean = setPrototypeOf([], null)
      for (let i = 0; i < n; i++) {
        const entry = getOwnPropertyDescriptor(output, i)
        if (!entry || !hasOwn(entry, "value") || !isSafeInteger(entry.value)) return "null"
        clean[i] = entry.value
      }
      return stringify(clean)
    }
  })()
`

interface Task { source: string, values: number[], timeoutMs: number }

async function execute({ source, values, timeoutMs }: Task) {
  const quickJS = await getQuickJS()
  using vm = quickJS.newContext()
  vm.runtime.setMemoryLimit(128 * 1024 * 1024)
  vm.runtime.setMaxStackSize(512 * 1024)
  const deadline = performance.now() + timeoutMs
  vm.runtime.setInterruptHandler(() => performance.now() >= deadline)

  // These handles belong to QuickJS. No Node functions, module loader or host objects
  // are exposed to guest JavaScript. Source is a string argument, never host code.
  using compile = vm.unwrapResult(vm.evalCode('body => Function("values", body)'))
  using body = vm.newString(source)
  using fn = vm.callFunction(compile, vm.undefined, body)
  if (fn.error) throw new Error('Compilation failed')
  using parse = vm.unwrapResult(vm.evalCode('JSON.parse'))
  using json = vm.newString(JSON.stringify(values))
  using input = vm.unwrapResult(vm.callFunction(parse, vm.undefined, json))
  using encode = vm.unwrapResult(vm.evalCode(encodeResult))
  using limit = vm.newNumber(values.length)

  const start = process.hrtime.bigint()
  using result = vm.callFunction(fn.value, vm.undefined, input)
  const elapsedNs = process.hrtime.bigint() - start
  if (result.error) throw new Error('Bot failed')

  using encoded = vm.callFunction(encode, vm.undefined, result.value, limit)
  if (encoded.error) throw new Error('Cannot read result')
  const output: unknown = JSON.parse(vm.getString(encoded.value))
  return { output, elapsedNs }
}

process.once('message', async (task: Task) => {
  try {
    process.send!(await execute(task))
  } catch {
    process.send!({ error: 'runtime_error' })
  }
})
