// Unit tests of the W15.4 writer comparison's pure pieces (node:test, run by `npm run test:eval -w e2e`).
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { writeFileSync } from 'node:fs'
import { sha256 } from '../short-requests/lib'
import { nearDuplicates } from '../writer-dev/lib'
import {
  ARM_SETUP,
  ARMS,
  COMPARISONS,
  INPUT_COUNT,
  INPUTS_FILE,
  JOB_HEADER,
  loadInputs,
  PROTOCOL_FILE,
  runFiles,
  useCaseNames,
  UUID,
  type FinalIr,
} from './lib'

test('the frozen inputs are the 44 test sources the protocol fixes', () => {
  const { inputs, sha256: digest, protocol } = loadInputs()
  assert.equal(inputs.length, INPUT_COUNT)
  assert.equal(protocol, '2026-12-03-writer-ft-protocol.md')
  assert.ok(readFileSync(PROTOCOL_FILE, 'utf8').includes(digest), 'the protocol names the SHA-256 of inputs.json')
  assert.deepEqual(
    inputs.map((i) => i.id),
    inputs.map((_, n) => `t${String(n + 1).padStart(2, '0')}`),
  )
  const slices = new Map<string, number>()
  for (const input of inputs) slices.set(input.slice, (slices.get(input.slice) ?? 0) + 1)
  assert.deepEqual(Object.fromEntries(slices), { 'test-seed-golden': 8, 'seen-domain': 16, 'unseen-domain': 20 })
  assert.ok(inputs.every((i) => /^[0-9a-f]{64}$/.test(i.goldTextSha256)))
})

test('inputs that break the procedure are refused', () => {
  const data = JSON.parse(readFileSync(INPUTS_FILE, 'utf8')) as { requests: { text: string; words: number }[] }
  const write = (value: unknown) => {
    const file = join(tmpdir(), `writer-ft-inputs-${process.pid}-${Math.random()}.json`)
    writeFileSync(file, JSON.stringify(value))
    return file
  }
  const long = structuredClone(data)
  long.requests[0]!.text =
    'one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen'
  long.requests[0]!.words = 16
  assert.throws(() => loadInputs(write(long)), /16 words/)
  const short = structuredClone(data)
  short.requests.pop()
  assert.throws(() => loadInputs(write(short)), /43 inputs/)
})

test('each arm runs its own writer and the comparisons decide writer-ft against the other two', () => {
  assert.deepEqual([...ARMS], ['direct', 'writer-1.1', 'writer-ft'])
  assert.deepEqual(ARM_SETUP.direct, { environment: null, promptVersion: null })
  assert.equal(ARM_SETUP['writer-1.1'].environment?.AI_WRITER_CHECK, 'true')
  assert.equal(ARM_SETUP['writer-ft'].environment?.AI_WRITER_PROMPT, 'writer-ft-1.0')
  assert.deepEqual(COMPARISONS, [
    ['writer-1.1', 'writer-ft'],
    ['direct', 'writer-ft'],
  ])
})

test('the jobs CSV holds numbers, never the texts of the run', () => {
  for (const column of ['draftText', 'useCaseNames', 'classNames', 'prompt', 'text']) {
    assert.ok(!(JOB_HEADER as readonly string[]).includes(column), column)
  }
  const files = runFiles('2026-12-03', 'm', '/out', '/private')
  assert.equal(files.jobs.replace(/\\/g, '/'), '/out/2026-12-03-writer-ft-m-jobs.csv')
  assert.equal(files.ir.replace(/\\/g, '/'), '/private/2026-12-03-m/ir.jsonl')
})

test('use case names come from the use case diagram of the final IR', () => {
  const ir: FinalIr = [
    { diagramId: 'd1', type: 'class', ir: { classes: [{ name: 'Order' }] } },
    {
      diagramId: 'd2',
      type: 'usecase',
      ir: { useCases: [{ name: 'Place Order' }, { name: 'Manage Orders' }, { name: 'Track Order' }, {}] },
    },
  ]
  assert.deepEqual(useCaseNames(ir), ['Place Order', 'Manage Orders', 'Track Order'])
  assert.deepEqual(useCaseNames(null), [])
  // The W15.1 rule: "Manage Orders" and "Track Order" share the object "order"; "Place Order" keeps its verb.
  assert.equal(nearDuplicates(useCaseNames(ir)).pairs, 1)
})

test('only a job id goes into the psql query', () => {
  assert.ok(UUID.test('0b4c7a1e-2f3d-4c5b-8a9e-112233445566'))
  assert.ok(!UUID.test("x'; DROP TABLE ai.jobs; --"))
  assert.equal(sha256('a'), 'ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb')
})
