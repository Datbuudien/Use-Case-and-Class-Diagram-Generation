import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { messages } from '@/messages/vi'

/** The frame the sign-in and sign-up forms share. */
export function AuthLayout({
  title,
  children,
  footer,
}: {
  title: string
  children: ReactNode
  footer: { question: string; linkLabel: string; to: string }
}) {
  return (
    <main className="flex min-h-svh flex-col items-center justify-center gap-6 p-6">
      <h1 className="text-2xl font-semibold">{messages.app.title}</h1>
      <section className="bg-card w-full max-w-sm rounded-lg border p-6 shadow-sm">
        <h2 className="mb-4 text-lg font-medium">{title}</h2>
        {children}
      </section>
      <p className="text-muted-foreground text-sm">
        {footer.question}{' '}
        <Link className="text-foreground underline underline-offset-4" to={footer.to}>
          {footer.linkLabel}
        </Link>
      </p>
    </main>
  )
}
