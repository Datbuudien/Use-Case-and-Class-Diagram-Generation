import type { FormEvent } from 'react'
import { Navigate, useSearchParams } from 'react-router'
import { AuthLayout } from '@/features/auth/AuthLayout'
import { safeReturnTo } from '@/features/auth/return-to'
import { useSession, useSignIn } from '@/features/auth'
import { messages } from '@/messages/vi'
import { errorMessage } from '@/shared/api/error-message'
import { Button } from '@/shared/ui/button'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'

export function LoginPage() {
  const [params] = useSearchParams()
  const session = useSession()
  const signIn = useSignIn()

  // Somebody who is already signed in has no business on this page; `returnTo` brings them where they were headed.
  if (session.data) return <Navigate to={safeReturnTo(params.get('returnTo'))} replace />

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    signIn.mutate({ email: String(form.get('email')), password: String(form.get('password')) })
  }

  return (
    <AuthLayout
      title={messages.auth.signInTitle}
      footer={{ question: messages.auth.noAccount, linkLabel: messages.auth.signUp, to: '/register' }}
    >
      <form className="grid gap-4" onSubmit={submit} noValidate>
        <div className="grid gap-2">
          <Label htmlFor="email">{messages.auth.email}</Label>
          <Input id="email" name="email" type="email" autoComplete="email" required autoFocus />
        </div>
        <div className="grid gap-2">
          <Label htmlFor="password">{messages.auth.password}</Label>
          <Input id="password" name="password" type="password" autoComplete="current-password" required />
        </div>
        {signIn.isError && (
          <p role="alert" className="text-destructive text-sm">
            {errorMessage(signIn.error)}
          </p>
        )}
        <Button type="submit" disabled={signIn.isPending}>
          {signIn.isPending ? messages.auth.signingIn : messages.auth.signIn}
        </Button>
      </form>
    </AuthLayout>
  )
}
