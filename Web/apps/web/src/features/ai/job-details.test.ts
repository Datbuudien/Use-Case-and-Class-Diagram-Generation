import { describe, expect, it } from 'vitest'
import { change, job, jobJson, lint } from '@/test/ai-jobs'
import { JobDetailSchema } from './api'
import { changeSummary, digestJob, formatCount, formatLatency } from './job-details'

describe('digestJob', () => {
  it('counts calls and repair rounds per diagram, in the order the job made them', () => {
    const digest = digestJob(
      job({}, [
        { step: 'usecase', attempt: 0, outcome: 'repair', lintErrors: [lint('orphan-usecase', 'useCases[uc3]')] },
        { step: 'usecase', attempt: 1, outcome: 'accepted' },
        { step: 'class', attempt: 0, outcome: 'rejected', lintErrors: [lint('output.not_json', '')] },
        { step: 'class', attempt: 0, outcome: 'repair', lintErrors: [lint('naming', 'classes[c1]')] },
        { step: 'class', attempt: 1, outcome: 'repair', lintErrors: [lint('naming', 'classes[c1]')] },
        { step: 'class', attempt: 2, outcome: 'accepted' },
      ]),
    )
    expect(digest.calls).toBe(6)
    expect(digest.attempts).toEqual([
      { step: 'usecase', calls: 2, repairRounds: 1 },
      { step: 'class', calls: 4, repairRounds: 2 },
    ])
    expect(digest.repairs.map((round) => [round.step, round.attempt, round.outcome, round.errors[0]?.code])).toEqual([
      ['usecase', 0, 'repair', 'orphan-usecase'],
      ['class', 0, 'rejected', 'output.not_json'],
      ['class', 0, 'repair', 'naming'],
      ['class', 1, 'repair', 'naming'],
    ])
  })

  it('orders calls by their sequence, not by how the list arrived', () => {
    const json = jobJson({}, [
      { step: 'edit', attempt: 0, outcome: 'repair', lintErrors: [lint('dup-name', 'actors[a2]')] },
      { step: 'edit', attempt: 1, outcome: 'accepted' },
    ])
    const steps = json.steps as { seq: number }[]
    json.steps = [...steps].reverse()
    const digest = digestJob(JobDetailSchema.parse(json))
    expect(digest.repairs.map((round) => round.attempt)).toEqual([0])
    expect(digest.attempts).toEqual([{ step: 'edit', calls: 2, repairRounds: 1 }])
  })

  it('reads the call that split an edit message into steps as a step of its own', () => {
    const json = jobJson({ task: 'edit' }, [
      { step: 'edit_split', attempt: 0, outcome: 'accepted', model: 'uml-writer-ollama' },
      { step: 'edit', attempt: 0, outcome: 'accepted' },
      { step: 'edit', attempt: 0, outcome: 'accepted' },
    ])
    const digest = digestJob(JobDetailSchema.parse(json))
    expect(digest.attempts).toEqual([
      { step: 'edit_split', calls: 1, repairRounds: 0 },
      { step: 'edit', calls: 2, repairRounds: 0 },
    ])
    expect(digest.models).toContain('uml-writer-ollama')
  })

  it('sums model time and tokens over every call, failed ones included', () => {
    const digest = digestJob(
      job({ status: 'failed', stage: 'failed', error: { code: 'model-timeout', message: 'slow' } }, [
        { step: 'usecase', attempt: 0, outcome: 'accepted', tokensIn: 1200, tokensOut: 800, latencyMs: 41_250 },
        { step: 'class', attempt: 0, outcome: 'timeout', tokensIn: 0, tokensOut: 0, latencyMs: 180_000 },
      ]),
    )
    expect([digest.latencyMs, digest.tokensIn, digest.tokensOut]).toEqual([221_250, 1200, 800])
  })

  it('names the models that answered by fallback, once each', () => {
    const digest = digestJob(
      job({}, [
        { step: 'usecase', attempt: 0, outcome: 'accepted', model: 'gemini/gemini-2.5-flash', fallback: true },
        { step: 'class', attempt: 0, outcome: 'repair', model: 'gemini/gemini-2.5-flash', fallback: true },
        { step: 'class', attempt: 1, outcome: 'accepted', fallback: false },
        { step: 'class', attempt: 2, outcome: 'error', model: 'uml-default', fallback: null },
      ]),
    )
    expect(digest.fallbackModels).toEqual(['gemini/gemini-2.5-flash'])
    expect(digest.models).toEqual(['gemini/gemini-2.5-flash', 'ollama/uml-qwen3-8b', 'uml-default'])
  })

  it('reports no fallback when every call came from the requested model', () => {
    const digest = digestJob(job({}, [{ step: 'edit', attempt: 0, outcome: 'accepted' }]))
    expect(digest.fallbackModels).toEqual([])
  })

  it('renders the change set into sentences in its own order, the same every time', () => {
    const changeSet = [
      change('added', 'class', 'Payment'),
      change('updated', 'attribute', 'total'),
      change('deleted', 'relation', 'association'),
      change('added', 'actor', 'Thủ thư', 'usecase'),
    ]
    const first = digestJob(job({ changeSet }))
    const second = digestJob(job({ changeSet: structuredClone(changeSet) }))
    expect(first.changeMessages).toEqual([
      'Đã thêm class Payment',
      'Đã cập nhật thuộc tính total',
      'Đã xoá quan hệ association',
      'Đã thêm actor Thủ thư',
    ])
    expect(second.changeMessages).toEqual(first.changeMessages)
    expect(first.counts).toEqual({ added: 2, updated: 1, deleted: 1 })
  })

  it('skips change entries this build cannot read instead of losing the whole job', () => {
    const digest = digestJob(
      job({ changeSet: [change('added', 'class', 'Order'), { op: 'renamed', kind: 'note', name: 'x' }] }),
    )
    expect(digest.changeMessages).toEqual(['Đã thêm class Order'])
  })

  it('keeps warnings and the lint errors a failed job was left with', () => {
    const digest = digestJob(
      job({
        status: 'failed',
        stage: 'failed',
        warnings: [lint('multi-edge-label', 'relations[e2]')],
        error: {
          code: 'lint-unrecoverable',
          message: 'still has errors',
          lintErrors: [lint('cycle', 'classes[c2]'), {}],
        },
      }),
    )
    expect(digest.warnings.map((issue) => issue.code)).toEqual(['multi-edge-label'])
    expect(digest.remainingErrors).toEqual([
      { code: 'cycle', path: 'classes[c2]', message: 'cycle message' },
      { code: '?', path: '', message: '' },
    ])
  })
})

describe('changeSummary', () => {
  it('lists the operations that happened, in a fixed order', () => {
    expect(changeSummary({ added: 2, updated: 1, deleted: 3 })).toBe('Đã thêm 2, cập nhật 1, xoá 3 phần tử')
    expect(changeSummary({ deleted: 1, added: 0, updated: 4 })).toBe('Đã cập nhật 4, xoá 1 phần tử')
    expect(changeSummary({ added: 5, updated: 0, deleted: 0 })).toBe('Đã thêm 5 phần tử')
  })

  it('says nothing when nothing changed', () => {
    expect(changeSummary({ added: 0, updated: 0, deleted: 0 })).toBeNull()
  })
})

describe('formatting', () => {
  it('writes seconds with one decimal and counts with Vietnamese grouping', () => {
    expect(formatLatency(82_800)).toBe('82,8 giây')
    expect(formatLatency(0)).toBe('0,0 giây')
    expect(formatCount(12_345)).toBe('12.345')
  })
})
