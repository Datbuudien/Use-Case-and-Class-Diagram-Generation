// What the sign-in and sign-up forms check before calling the server, so a typo is pointed at on its own field
// instead of coming back as one sentence for the whole form. The server still checks everything again.
import { messages } from '@/messages/vi'

export const PASSWORD_MIN_LENGTH = 8

/** Loose on purpose: something@something.something. The auth service has the final word. */
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export type FieldErrors<K extends string> = Partial<Record<K, string>>

export type SignInFields = { email: string; password: string }
export type SignUpFields = SignInFields & { displayName: string }

function checkEmail(email: string): string | undefined {
  if (email.trim() === '') return messages.auth.emailRequired
  if (!EMAIL.test(email.trim())) return messages.auth.emailInvalid
  return undefined
}

const withoutEmpty = <K extends string>(errors: Record<K, string | undefined>): FieldErrors<K> =>
  Object.fromEntries(Object.entries(errors).filter(([, message]) => message !== undefined)) as FieldErrors<K>

/** Sign-in only needs something in both fields: an old password may predate today's length rule. */
export function checkSignIn({ email, password }: SignInFields): FieldErrors<keyof SignInFields> {
  return withoutEmpty({
    email: checkEmail(email),
    password: password === '' ? messages.auth.passwordRequired : undefined,
  })
}

export function checkSignUp({ displayName, email, password }: SignUpFields): FieldErrors<keyof SignUpFields> {
  return withoutEmpty({
    displayName: displayName.trim() === '' ? messages.auth.displayNameRequired : undefined,
    email: checkEmail(email),
    password:
      password === ''
        ? messages.auth.passwordRequired
        : password.length < PASSWORD_MIN_LENGTH
          ? messages.auth.passwordTooShort(PASSWORD_MIN_LENGTH, password.length)
          : undefined,
  })
}
