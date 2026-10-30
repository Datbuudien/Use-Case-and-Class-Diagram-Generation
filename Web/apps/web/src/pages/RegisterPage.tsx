import { Loader2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Navigate } from 'react-router'
import { AuthLayout } from '@/features/auth/AuthLayout'
import { checkSignUp, PASSWORD_MIN_LENGTH, type FieldErrors, type SignUpFields } from '@/features/auth/form-checks'
import { useSession, useSignUp } from '@/features/auth'
import { messages } from '@/messages/vi'
import { errorMessage } from '@/shared/api/error-message'
import { Button } from '@/shared/ui/button'
import { FieldMessage, FormAlert } from '@/shared/ui/form-alert'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { PasswordInput } from '@/shared/ui/password-input'

const EMPTY: SignUpFields = { displayName: '', email: '', password: '' }

export function RegisterPage() {
  const session = useSession()
  const signUp = useSignUp()
  const [fields, setFields] = useState(EMPTY)
  // Problems are only pointed out after a first attempt; from then on they follow what is typed.
  const [tried, setTried] = useState(false)

  if (session.data) return <Navigate to="/" replace />

  const errors: FieldErrors<keyof SignUpFields> = tried ? checkSignUp(fields) : {}
  const field = (name: keyof SignUpFields) => ({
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
    if (Object.keys(checkSignUp(fields)).length > 0) return
    signUp.mutate({ email: fields.email.trim(), password: fields.password, displayName: fields.displayName.trim() })
  }

  return (
    <AuthLayout
      title={messages.auth.signUpTitle}
      subtitle={messages.auth.signUpSubtitle}
      footer={{ question: messages.auth.haveAccount, linkLabel: messages.auth.signIn, to: '/login' }}
    >
      <form className="grid gap-4" onSubmit={submit} noValidate>
        <div className="grid gap-2">
          <Label htmlFor="displayName">{messages.auth.displayName}</Label>
          <Input
            {...field('displayName')}
            autoComplete="name"
            placeholder={messages.auth.displayNamePlaceholder}
            autoFocus
          />
          <FieldMessage id="displayName-message" error={errors.displayName} />
        </div>
        <div className="grid gap-2">
          <Label htmlFor="email">{messages.auth.email}</Label>
          <Input {...field('email')} type="email" autoComplete="email" placeholder={messages.auth.emailPlaceholder} />
          <FieldMessage id="email-message" error={errors.email} />
        </div>
        <div className="grid gap-2">
          <Label htmlFor="password">{messages.auth.password}</Label>
          <PasswordInput
            {...field('password')}
            autoComplete="new-password"
            minLength={PASSWORD_MIN_LENGTH}
            placeholder={messages.auth.passwordPlaceholder}
          />
          <FieldMessage id="password-message" error={errors.password} hint={messages.auth.passwordHint} />
        </div>
        {signUp.isError && <FormAlert>{errorMessage(signUp.error)}</FormAlert>}
        <Button type="submit" size="lg" disabled={signUp.isPending}>
          {signUp.isPending && <Loader2 className="animate-spin" aria-hidden />}
          {signUp.isPending ? messages.auth.signingUp : messages.auth.signUp}
        </Button>
      </form>
    </AuthLayout>
  )
}
