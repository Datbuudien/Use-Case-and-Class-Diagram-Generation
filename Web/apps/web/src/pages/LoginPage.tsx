import { Loader2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Navigate, useSearchParams } from 'react-router'
import { AuthLayout } from '@/features/auth/AuthLayout'
import { checkSignIn, type FieldErrors, type SignInFields } from '@/features/auth/form-checks'
import { safeReturnTo } from '@/features/auth/return-to'
import { useSession, useSignIn } from '@/features/auth'
import { messages } from '@/messages/vi'
import { errorMessage } from '@/shared/api/error-message'
import { Button } from '@/shared/ui/button'
import { FieldMessage, FormAlert } from '@/shared/ui/form-alert'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { PasswordInput } from '@/shared/ui/password-input'

const EMPTY: SignInFields = { email: '', password: '' }

export function LoginPage() {
  const [params] = useSearchParams()
  const session = useSession()
  const signIn = useSignIn()
  const [fields, setFields] = useState(EMPTY)
  // Problems are only pointed out after a first attempt; from then on they follow what is typed.
  const [tried, setTried] = useState(false)

  // Somebody who is already signed in has no business on this page; `returnTo` brings them where they were headed.
  if (session.data) return <Navigate to={safeReturnTo(params.get('returnTo'))} replace />

  const errors: FieldErrors<keyof SignInFields> = tried ? checkSignIn(fields) : {}
  const field = (name: keyof SignInFields) => ({
    id: name,
    name,
    value: fields[name],
    'aria-invalid': errors[name] !== undefined,
    'aria-describedby': `${name}-message`,
    onChange: (event: { target: { value: string } }) => setFields({ ...fields, [name]: event.target.value }),
  })

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setTried(true)
    if (Object.keys(checkSignIn(fields)).length > 0) return
    signIn.mutate({ email: fields.email.trim(), password: fields.password })
  }

  return (
    <AuthLayout
      title={messages.auth.signInTitle}
      subtitle={messages.auth.signInSubtitle}
      footer={{ question: messages.auth.noAccount, linkLabel: messages.auth.signUp, to: '/register' }}
    >
      <form className="grid gap-4" onSubmit={submit} noValidate>
        <div className="grid gap-2">
          <Label htmlFor="email">{messages.auth.email}</Label>
          <Input
            {...field('email')}
            type="email"
            autoComplete="email"
            placeholder={messages.auth.emailPlaceholder}
            autoFocus
          />
          <FieldMessage id="email-message" error={errors.email} />
        </div>
        <div className="grid gap-2">
          <Label htmlFor="password">{messages.auth.password}</Label>
          <PasswordInput
            {...field('password')}
            autoComplete="current-password"
            placeholder={messages.auth.passwordPlaceholder}
          />
          <FieldMessage id="password-message" error={errors.password} />
        </div>
        {signIn.isError && <FormAlert>{errorMessage(signIn.error)}</FormAlert>}
        <Button type="submit" size="lg" disabled={signIn.isPending}>
          {signIn.isPending && <Loader2 className="animate-spin" aria-hidden />}
          {signIn.isPending ? messages.auth.signingIn : messages.auth.signIn}
        </Button>
      </form>
    </AuthLayout>
  )
}
