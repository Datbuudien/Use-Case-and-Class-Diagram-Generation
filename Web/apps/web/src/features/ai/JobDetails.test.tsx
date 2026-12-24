import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { messages } from '@/messages'
import { change, job, lint } from '@/test/ai-jobs'
import { JobDetails } from './JobDetails'

const details = () => screen.getByTestId('job-details')
const texts = (testId: string) => screen.queryAllByTestId(testId).map((element) => element.textContent)

describe('JobDetails', () => {
  it('shows a running job with the calls made so far and no change list yet', () => {
    render(
      <JobDetails
        job={job({ status: 'running', stage: 'repairing', snapshotId: null, changeSet: null, finishedAt: null }, [
          { step: 'usecase', attempt: 0, outcome: 'repair', lintErrors: [lint('orphan-usecase', 'useCases[uc2]')] },
        ])}
      />,
    )
    expect(details()).toHaveAttribute('data-status', 'running')
    expect(screen.getByTestId('job-running')).toHaveTextContent(messages.ai.stages.repairing(1))
    expect(screen.getByTestId('job-attempt')).toHaveTextContent('Use case diagram: 1 lần gọi mô hình')
    expect(texts('job-repair-error')).toEqual(['orphan-usecase useCases[uc2] — orphan-usecase message'])
    expect(screen.queryByTestId('job-change-summary')).toBeNull()
    expect(screen.queryByTestId('job-error')).toBeNull()
  })

  it('shows a queued job that has not called the model yet', () => {
    render(<JobDetails job={job({ status: 'queued', stage: 'queued', changeSet: null, startedAt: null })} />)
    expect(screen.getByTestId('job-running')).toHaveTextContent(messages.ai.stages.queued)
    expect(screen.getByTestId('job-attempts')).toHaveTextContent(messages.ai.history.noCalls)
    expect(screen.getByTestId('job-tokens')).toHaveTextContent('0 vào · 0 ra')
  })

  it('shows a finished job: attempts, model time, tokens and what changed, from the change set', () => {
    render(
      <JobDetails
        job={job(
          {
            changeSet: [
              change('added', 'actor', 'Thủ thư', 'usecase'),
              change('updated', 'usecase', 'Mượn sách', 'usecase'),
              change('added', 'class', 'Payment'),
              change('deleted', 'relation', 'association'),
            ],
          },
          [
            { step: 'usecase', attempt: 0, outcome: 'accepted', tokensIn: 1500, tokensOut: 700, latencyMs: 30_100 },
            {
              step: 'class',
              attempt: 0,
              outcome: 'repair',
              tokensIn: 2000,
              tokensOut: 900,
              latencyMs: 40_000,
              lintErrors: [lint('multiplicity-required', 'relations[e1]')],
            },
            { step: 'class', attempt: 1, outcome: 'accepted', tokensIn: 2500, tokensOut: 950, latencyMs: 12_700 },
          ],
        )}
      />,
    )
    expect(details()).toHaveAttribute('data-status', 'succeeded')
    expect(screen.queryByTestId('job-running')).toBeNull()
    expect(texts('job-attempt')).toEqual([
      'Use case diagram: 1 lần gọi mô hình',
      'Class diagram: 2 lần gọi mô hình, 1 vòng sửa lỗi',
    ])
    expect(screen.getByTestId('job-latency')).toHaveTextContent('82,8 giây')
    expect(screen.getByTestId('job-tokens')).toHaveTextContent('6.000 vào · 2.550 ra')
    expect(within(screen.getByTestId('job-fallback')).getByText(messages.ai.history.fallbackNotUsed)).toHaveAttribute(
      'data-used',
      'false',
    )
    expect(screen.getAllByTestId('job-repair')).toHaveLength(1)
    expect(screen.getByTestId('job-repair')).toHaveTextContent('Class diagram · lần 1')
    expect(screen.getByTestId('job-change-summary')).toHaveTextContent('Đã thêm 2, cập nhật 1, xoá 1 phần tử')
    expect(texts('job-change')).toEqual([
      'Đã thêm actor Thủ thư',
      'Đã cập nhật use case Mượn sách',
      'Đã thêm class Payment',
      'Đã xoá quan hệ association',
    ])
  })

  it('shows a finished job that changed nothing, and its warnings', () => {
    render(
      <JobDetails
        job={job({ changeSet: [], warnings: [lint('multi-edge-label', 'relations[e3]')] }, [
          { step: 'edit', attempt: 0, outcome: 'accepted-with-warnings' },
        ])}
      />,
    )
    expect(screen.getByTestId('job-change-summary')).toHaveTextContent(messages.ai.history.noChanges)
    expect(screen.queryAllByTestId('job-change')).toHaveLength(0)
    expect(screen.getByTestId('job-warnings')).toHaveTextContent(messages.ai.history.warnings(1))
    expect(screen.getByTestId('job-warning')).toHaveAttribute('data-code', 'multi-edge-label')
    expect(screen.queryAllByTestId('job-repair')).toHaveLength(0)
  })

  it('shows a job that failed on lint: the reason, every repair round and the errors left', () => {
    render(
      <JobDetails
        job={job(
          {
            status: 'failed',
            stage: 'failed',
            snapshotId: null,
            changeSet: null,
            error: {
              code: 'lint-unrecoverable',
              message: 'the class diagram still has errors: after 2 repair round(s)',
              lintErrors: [lint('cycle', 'classes[c2]'), lint('unknown-type', 'classes[c1].attributes[due]')],
            },
          },
          [
            { step: 'usecase', attempt: 0, outcome: 'accepted' },
            { step: 'class', attempt: 0, outcome: 'repair', lintErrors: [lint('cycle', 'classes[c2]')] },
            { step: 'class', attempt: 1, outcome: 'repair', lintErrors: [lint('cycle', 'classes[c2]')] },
            {
              step: 'class',
              attempt: 2,
              outcome: 'repair',
              lintErrors: [lint('cycle', 'classes[c2]'), lint('unknown-type', 'classes[c1].attributes[due]')],
            },
          ],
        )}
      />,
    )
    expect(details()).toHaveAttribute('data-status', 'failed')
    expect(screen.getByTestId('job-error')).toHaveTextContent(messages.ai.errors['lint-unrecoverable'])
    expect(screen.getByTestId('job-error')).toHaveAttribute('data-code', 'lint-unrecoverable')
    expect(texts('job-attempt')[1]).toBe('Class diagram: 3 lần gọi mô hình, 2 vòng sửa lỗi')
    expect(screen.getAllByTestId('job-repair').map((round) => round.dataset.attempt)).toEqual(['0', '1', '2'])
    expect(screen.getAllByTestId('job-remaining-error').map((issue) => issue.dataset.code)).toEqual([
      'cycle',
      'unknown-type',
    ])
    // A failed job wrote nothing: no change list, not even "nothing changed".
    expect(screen.queryByTestId('job-change-summary')).toBeNull()
  })

  it('says a fallback model answered, and which one', () => {
    render(
      <JobDetails
        job={job({ task: 'edit', changeSet: [change('added', 'method', 'pay')] }, [
          { step: 'edit', attempt: 0, outcome: 'error', model: 'uml-default', fallback: null, latencyMs: 2_000 },
          {
            step: 'edit',
            attempt: 0,
            outcome: 'accepted',
            model: 'gemini/gemini-2.5-flash',
            fallback: true,
            latencyMs: 6_500,
          },
        ])}
      />,
    )
    const fallback = within(screen.getByTestId('job-fallback')).getByText(
      messages.ai.history.fallbackUsed('gemini/gemini-2.5-flash'),
    )
    expect(fallback).toHaveAttribute('data-used', 'true')
    expect(screen.getByTestId('job-models')).toHaveTextContent('uml-default, gemini/gemini-2.5-flash')
    expect(screen.getByTestId('job-latency')).toHaveTextContent('8,5 giây')
    expect(texts('job-change')).toEqual(['Đã thêm phương thức pay'])
  })

  it('shows a cancelled job without a change list or an error', () => {
    render(<JobDetails job={job({ status: 'cancelled', stage: 'cancelled', changeSet: null, snapshotId: null })} />)
    expect(details()).toHaveAttribute('data-status', 'cancelled')
    expect(screen.queryByTestId('job-running')).toBeNull()
    expect(screen.queryByTestId('job-error')).toBeNull()
    expect(screen.queryByTestId('job-change-summary')).toBeNull()
  })
})
