import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { messages } from '@/messages/vi'
import { AiPanel } from './AiPanel'

describe('AiPanel', () => {
  it('is visible but does nothing, and says when it will do something', () => {
    render(<AiPanel />)

    const panel = screen.getByTestId('ai-panel')
    expect(panel).toHaveTextContent(messages.ai.comingSoon)
    expect(screen.getByLabelText(messages.ai.requirementsLabel)).toBeDisabled()
    expect(screen.getByRole('button', { name: messages.ai.generate })).toBeDisabled()
  })
})
