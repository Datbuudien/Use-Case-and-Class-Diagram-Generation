import type { FormEvent } from 'react'
import { Navigate } from 'react-router'
import { AuthLayout } from '@/features/auth/AuthLayout'
import { useSession, useSignUp } from '@/features/auth'
import { messages } from '@/messages/vi'
import { errorMessage } from '@/shared/api/error-message'
import { Button } from '@/shared/ui/button'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'

const PASSWORD_MIN_LENGTH = 8

export function RegisterPage() {
  const session = useSession()
  const signUp = useSignUp()

  if (session.data) return <Navigate to="/" replace />

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    signUp.mutate({
      email: String(form.get('email')),
      password: String(form.get('password')),
      displayName: String(form.get('displayName')),
    })
  }

  return (
    <AuthLayout
      title={messages.auth.signUpTitle}
      footer={{ question: messages.auth.haveAccount, linkLabel: messages.auth.signIn, to: '/login' }}
    >
      <form className="grid gap-4" onSubmit={submit} noValidate>
        <div className="grid gap-2">
          <Label htmlFor="displayName">{messages.auth.displayName}</Label>
          <Input id="displayName" name="displayName" autoComplete="name" required autoFocus />
        </div>
        <div className="grid gap-2">
          <Label htmlFor="email">{messages.auth.email}</Label>
          <Input id="email" name="email" type="email" autoComplete="email" required />
        </div>
        <div className="grid gap-2">
          <Label htmlFor="password">{messages.auth.password}</Label>
          <Input
            id="password"
            name="password"
            type="password"
            autoComplete="new-password"
            minLength={PASSWORD_MIN_LENGTH}
            required
            aria-describedby="password-hint"
          />
          <p id="password-hint" className="text-muted-foreground text-xs">
            {messages.auth.passwordHint}
          </p>
        </div>
        {signUp.isError && (
          <p role="alert" className="text-destructive text-sm">
            {errorMessage(signUp.error)}
          </p>
        )}
        <Button type="submit" disabled={signUp.isPending}>
          {signUp.isPending ? messages.auth.signingUp : messages.auth.signUp}
        </Button>
      </form>
    </AuthLayout>
  )
}
