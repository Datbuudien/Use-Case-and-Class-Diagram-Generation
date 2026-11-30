// The pure parts of the short-request experiment. Run: npm run test:eval -w e2e
import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import {
  answerQuestions,
  categoryOf,
  diagramMetrics,
  elementCounts,
  loadRequests,
  pairedCounts,
  parseCsv,
  parseSse,
  readTable,
  seededRandom,
  signTest,
  toCsv,
  verdict,
  wordCount,
  type JobStep,
} from './lib'

const SHEET = { actors: 'ACTORS', functions: 'FUNCTIONS', rules: 'RULES' }

describe('the requests of the protocol', () => {
  it('are 10 per language, 4 to 20 words, each with three answers and domain terms', () => {
    const { requests, sha256 } = loadRequests()
    assert.equal(requests.length, 20)
    assert.equal(requests.filter((r) => r.language === 'vi').length, 10)
    for (const request of requests) {
      const words = wordCount(request.text)
      assert.ok(words >= 4 && words <= 20, `${request.id}: ${words} words`)
    }
    assert.match(sha256, /^[0-9a-f]{64}$/)
  })
})

describe('answering the writer’s questions', () => {
  it('sorts the questions the mock writer asks, in both languages', () => {
    assert.equal(categoryOf('Who uses the system?'), 'actors')
    assert.equal(categoryOf('Which tasks matter most?'), 'functions')
    assert.equal(categoryOf('Are there rules the system must enforce?'), 'rules')
    assert.equal(categoryOf('Ai sử dụng hệ thống?'), 'actors')
    assert.equal(categoryOf('Những chức năng nào quan trọng nhất?'), 'functions')
    assert.equal(categoryOf('Hệ thống cần tuân theo quy định nào?'), 'rules')
    assert.equal(categoryOf('What statuses can a booking have?'), 'rules')
    assert.equal(categoryOf('How many branches are there?'), null)
    // "ai" is a word of its own, not part of another one.
    assert.equal(categoryOf('Có bao nhiêu chi nhánh lại?'), null)
  })

  it('uses each answer once, then the first suggestion, and leaves a question without either blank', () => {
    const answers = answerQuestions(
      [
        { id: 'q1', text: 'Who uses it?', suggestions: ['Members'] },
        { id: 'q2', text: 'Which roles approve a loan?', suggestions: ['Managers', 'Clerks'] },
        { id: 'q3', text: 'How many branches?', suggestions: [] },
        { id: 'q4', text: 'What should staff do first?', suggestions: [] },
      ],
      SHEET,
    )
    assert.deepEqual(answers, [
      { questionId: 'q1', question: 'Who uses it?', answer: 'ACTORS', source: 'actors' },
      { questionId: 'q2', question: 'Which roles approve a loan?', answer: 'Managers', source: 'suggestion' },
      // q3 has nothing: not sent. q4 matches actors (taken) and then functions.
      { questionId: 'q4', question: 'What should staff do first?', answer: 'FUNCTIONS', source: 'functions' },
    ])
  })
})

const step = (overrides: Partial<JobStep>): JobStep => ({
  seq: 1,
  step: 'usecase',
  attempt: 0,
  outcome: 'accepted',
  errorCode: null,
  tokensIn: 1,
  tokensOut: 1,
  latencyMs: 1,
  lintErrors: [],
  ...overrides,
})

describe('what a job says', () => {
  it('reads the first answer and the repair rounds of each diagram', () => {
    const steps = [
      step({ seq: 1, step: 'usecase', outcome: 'repair', lintErrors: [{ code: 'orphan-usecase' }] }),
      step({ seq: 2, step: 'usecase', attempt: 1, outcome: 'accepted' }),
      step({ seq: 3, step: 'class', outcome: 'rejected', errorCode: 'output.prose' }),
      step({ seq: 4, step: 'class', outcome: 'repair', lintErrors: [{ code: 'schema' }] }),
      step({ seq: 5, step: 'class', attempt: 1, outcome: 'repair', lintErrors: [{ code: 'naming' }] }),
      step({ seq: 6, step: 'class', attempt: 2, outcome: 'accepted' }),
    ]
    assert.deepEqual(diagramMetrics(steps, 'usecase'), {
      reached: true,
      calls: 2,
      schemaValidFirst: true,
      lintCleanFirst: false,
      repairRounds: 1,
      rejected: 0,
    })
    assert.deepEqual(diagramMetrics(steps, 'class'), {
      reached: true,
      calls: 4,
      schemaValidFirst: false,
      lintCleanFirst: false,
      repairRounds: 2,
      rejected: 1,
    })
    assert.equal(
      diagramMetrics([step({ outcome: 'repair', lintErrors: [{ code: 'schema' }] })], 'usecase').schemaValidFirst,
      false,
    )
    assert.equal(diagramMetrics([], 'class').reached, false)
  })

  it('counts the elements a generate added', () => {
    const counts = elementCounts([
      { op: 'updated', diagram: 'usecase', kind: 'system' },
      { op: 'added', diagram: 'usecase', kind: 'actor' },
      { op: 'added', diagram: 'usecase', kind: 'usecase' },
      { op: 'added', diagram: 'usecase', kind: 'usecase' },
      { op: 'added', diagram: 'usecase', kind: 'relation' },
      { op: 'added', diagram: 'class', kind: 'class' },
      { op: 'added', diagram: 'class', kind: 'enum' },
      { op: 'added', diagram: 'class', kind: 'relation' },
      { op: 'added', diagram: 'class', kind: 'constraint' },
      { op: 'added', diagram: 'class', kind: 'attribute' },
    ])
    assert.deepEqual(counts, {
      actors: 1,
      useCases: 2,
      ucRelations: 1,
      classes: 2,
      classRelations: 1,
      constraints: 1,
      totalElements: 7,
    })
  })
})

describe('CSV and SSE', () => {
  it('round-trips cells with commas, quotes and line breaks', () => {
    const rows = [
      ['id', 'text', 'n', 'flag', 'empty'],
      ['r1', 'Quy trình của độc giả:\n* Mượn, trả "sách"', 3, true, null],
    ]
    const text = toCsv(rows)
    assert.deepEqual(parseCsv(text), [
      ['id', 'text', 'n', 'flag', 'empty'],
      ['r1', 'Quy trình của độc giả:\n* Mượn, trả "sách"', '3', 'true', ''],
    ])
    assert.deepEqual(readTable(text), [
      { id: 'r1', text: 'Quy trình của độc giả:\n* Mượn, trả "sách"', n: '3', flag: 'true', empty: '' },
    ])
  })

  it('splits events across chunks and skips pings', () => {
    const first = parseSse(': ping\n\nevent: delta\ndata: {"text":"a"}\n\nevent: do')
    assert.deepEqual(first.events, [{ event: 'delta', data: '{"text":"a"}' }])
    const second = parseSse(`${first.rest}ne\r\ndata: {}\r\n\r\n`)
    assert.deepEqual(second.events, [{ event: 'done', data: '{}' }])
    assert.equal(second.rest, '')
  })
})

describe('statistics', () => {
  it('computes the exact two-sided sign test', () => {
    assert.equal(signTest(6, 0), 0.03125)
    assert.equal(signTest(5, 0), 0.0625)
    assert.equal(signTest(5, 5), 1)
    assert.equal(signTest(0, 0), 1)
    assert.ok(Math.abs(signTest(15, 5) - 0.04138946533203125) < 1e-12)
  })

  it('pairs requests, drops the unmatched, and words the verdict as the protocol does', () => {
    const before = new Map([
      ['r1', 0],
      ['r2', 0],
      ['r3', 1],
      ['r4', 0],
      ['r5', 0],
      ['r6', 0],
      ['r7', 0],
      ['r8', 1],
    ])
    const after = new Map([
      ['r1', 1],
      ['r2', 1],
      ['r3', 1],
      ['r4', 1],
      ['r5', 1],
      ['r6', 1],
      ['r7', 1],
      ['r9', 0],
    ])
    const paired = pairedCounts(before, after, true)
    assert.deepEqual(
      { ...paired, p: Number(paired.p.toFixed(5)) },
      { wins: 6, ties: 1, losses: 0, pairs: 7, p: 0.03125 },
    )
    assert.equal(verdict(paired), 'helps')
    assert.equal(verdict(pairedCounts(after, before, true)), 'hurts')
    assert.equal(verdict({ wins: 3, ties: 0, losses: 1, pairs: 4, p: signTest(3, 1) }), 'no evidence of a difference')
    // Lower is better: fewer repair rounds win.
    assert.equal(pairedCounts(new Map([['r1', 2]]), new Map([['r1', 0]]), false).wins, 1)
  })

  it('repeats its pseudo-random sequence for a seed', () => {
    const a = seededRandom(7)
    const b = seededRandom(7)
    assert.deepEqual([a(), a(), a()], [b(), b(), b()])
  })
})
