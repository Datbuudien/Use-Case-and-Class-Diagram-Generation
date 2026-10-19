// The examples in contract/ are what the AI service will be written against in W7. A fixture that drifts from the
// code is worse than none, so they are checked here: the request against the schema the server really parses, and
// the response against the shape the server really produces.
import { readFile } from 'node:fs/promises'
import { randomUUID } from 'node:crypto'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { listDiagrams } from '@uml/diagram-core'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { TOLERATED_LINT_CODES } from '../src/apply'
import { ApplyBody } from '../src/internal-api'
import { openDocument, startStack, waitFor, type CollabStack } from './support/collab-stack'

const CONTRACT_DIR = fileURLToPath(new URL('../contract', import.meta.url))

const fixture = async (name: string): Promise<Record<string, unknown>> =>
  JSON.parse(await readFile(path.join(CONTRACT_DIR, name), 'utf8')) as Record<string, unknown>

const isRecord = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === 'object' && !Array.isArray(value)

/**
 * Whether two values are the same kind of thing all the way down: the same fields, holding the same kinds of value.
 * Ids, names and how many entries a list happens to have are all allowed to differ — a list that is empty on one
 * side says nothing about the shape of its entries, and a field that only some entries carry (`key` is absent on the
 * system of a use case diagram, which has no element of its own) is compared across every entry of both sides.
 */
function sameShape(a: unknown, b: unknown, where = '$'): string | null {
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length === 0 || b.length === 0) return null
    return sameShape(merged(a), merged(b), `${where}[]`)
  }
  if (isRecord(a) && isRecord(b)) {
    const fields = new Set([...Object.keys(a), ...Object.keys(b)])
    for (const field of fields) {
      if (!(field in a)) return `${where}.${field} is only in the answer`
      if (!(field in b)) return `${where}.${field} is only in the example`
      const problem = sameShape(a[field], b[field], `${where}.${field}`)
      if (problem) return problem
    }
    return null
  }
  return typeof a === typeof b ? null : `${where} is ${typeof a}, the example has ${typeof b}`
}

/** One value standing for every entry of a list: objects contribute their fields, so optional ones are seen. */
function merged(items: readonly unknown[]): unknown {
  if (!items.every(isRecord)) return items[0]
  return Object.assign({}, ...items)
}

let stack: CollabStack

beforeAll(async () => {
  stack = await startStack()
}, 180_000)

afterAll(async () => stack.stop())

describe('the published contract of /apply', () => {
  it('publishes exactly the lint codes the server lets a caller accept', async () => {
    const published = (await fixture('tolerated-lint.json')) as { codes: string[] }

    expect(published.codes).toEqual([...TOLERATED_LINT_CODES])
  })

  it('has a request example the server accepts', async () => {
    const request = await fixture('apply.request.example.json')

    expect(() => ApplyBody.parse(request)).not.toThrow()
  })

  it('has a response example shaped like what the server answers', async () => {
    const [request, example] = await Promise.all([
      fixture('apply.request.example.json'),
      fixture('apply.response.example.json'),
    ])
    const projectId = randomUUID()
    const client = await openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' }))
    const { value: diagrams } = await waitFor(() => {
      const found = listDiagrams(client.doc)
      return found.length === 2 ? found : undefined
    })

    // The example names diagrams of its own; this project has its own keys.
    const body = {
      ...request,
      diagrams: (request.diagrams as Record<string, unknown>[]).map((diagram) => ({
        ...diagram,
        diagramId: diagrams.find((candidate) => candidate.type === diagram.type)!.id,
        idToKey: undefined,
      })),
    }
    const response = await stack.internal('POST', `/internal/docs/${projectId}/apply`, body)
    const answered = (await response.json()) as Record<string, unknown>

    expect(response.status).toBe(200)
    expect(sameShape(answered, example)).toBeNull()
    client.close()
  })
})
