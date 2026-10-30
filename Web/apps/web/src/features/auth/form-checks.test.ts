import { describe, expect, it } from 'vitest'
import { messages } from '@/messages/vi'
import { checkSignIn, checkSignUp } from './form-checks'

describe('checkSignIn', () => {
  it('accepts any non-empty password, however short', () => {
    expect(checkSignIn({ email: 'a@b.vn', password: 'x' })).toEqual({})
  })

  it('points at each empty field', () => {
    expect(checkSignIn({ email: ' ', password: '' })).toEqual({
      email: messages.auth.emailRequired,
      password: messages.auth.passwordRequired,
    })
  })
})

describe('checkSignUp', () => {
  it('passes a complete form', () => {
    expect(checkSignUp({ displayName: 'Đạt', email: 'dat@uml.local', password: '12345678' })).toEqual({})
  })

  it('explains a malformed email and a short password', () => {
    expect(checkSignUp({ displayName: 'Đạt', email: 'dat@uml', password: '1234' })).toEqual({
      email: messages.auth.emailInvalid,
      password: messages.auth.passwordTooShort(8, 4),
    })
  })

  it('asks for a display name', () => {
    expect(checkSignUp({ displayName: '  ', email: 'dat@uml.local', password: '12345678' })).toEqual({
      displayName: messages.auth.displayNameRequired,
    })
  })
})
