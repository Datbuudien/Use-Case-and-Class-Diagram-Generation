import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { BrandMark } from '@/shared/ui/brand-mark'
import { messages } from '@/messages'
import { LanguageToggle } from '@/shared/ui/language-toggle'
import { ThemeToggle } from '@/shared/ui/theme-toggle'

/** The frame the sign-in and sign-up forms share. */
export function AuthLayout({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string
  subtitle?: string
  children: ReactNode
  footer: { question: string; linkLabel: string; to: string }
}) {
  return (
    <main className="relative flex min-h-svh flex-col items-center justify-center gap-6 overflow-hidden p-6">
      {/* The canvas grid behind the form, fading out towards the edges: the same surface the editor draws on. */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 [mask-image:radial-gradient(ellipse_at_center,black_30%,transparent_75%)]"
        style={{
          backgroundImage:
            'linear-gradient(var(--uml-grid) 1px, transparent 1px), linear-gradient(90deg, var(--uml-grid) 1px, transparent 1px)',
          backgroundSize: '40px 40px',
        }}
      />
      <div className="absolute top-4 right-4 flex items-center gap-1">
        <LanguageToggle />
        <ThemeToggle />
      </div>
      <div className="relative flex flex-col items-center gap-2 text-center">
        <h1>
          <BrandMark size="lg" />
        </h1>
        <p className="text-muted-foreground text-sm">{messages.app.tagline}</p>
      </div>
      <section className="bg-card relative w-full max-w-sm rounded-2xl border p-7 shadow-lg shadow-slate-900/5">
        <div className="mb-5 grid gap-1">
          <h2 className="text-lg font-semibold">{title}</h2>
          {subtitle && <p className="text-muted-foreground text-sm">{subtitle}</p>}
        </div>
        {children}
      </section>
      <p className="text-muted-foreground relative text-sm">
        {footer.question}{' '}
        <Link className="text-primary font-medium underline-offset-4 hover:underline" to={footer.to}>
          {footer.linkLabel}
        </Link>
      </p>
    </main>
  )
}
