import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { BrandMark } from '@/shared/ui/brand-mark'
import { LanguageToggle } from '@/shared/ui/language-toggle'
import { ThemeToggle } from '@/shared/ui/theme-toggle'
import { AuthPreview } from './AuthPreview'

/**
 * The frame the sign-in and sign-up forms share: the form on the left, and on a wide screen what the product makes on
 * the right.
 */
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
    <div className="bg-surface grid min-h-svh lg:grid-cols-[minmax(28rem,1fr)_1.15fr]">
      <div className="flex flex-col px-5 py-5 sm:px-8">
        <div className="flex items-center justify-between gap-4">
          <BrandMark />
          <div className="flex items-center gap-1">
            <LanguageToggle />
            <ThemeToggle />
          </div>
        </div>
        <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center gap-6 py-10">
          <div className="grid gap-1.5">
            <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
            {subtitle && <p className="text-muted-foreground text-sm">{subtitle}</p>}
          </div>
          {children}
          <p className="text-muted-foreground text-sm">
            {footer.question}{' '}
            <Link className="text-primary font-medium underline-offset-4 hover:underline" to={footer.to}>
              {footer.linkLabel}
            </Link>
          </p>
        </main>
      </div>
      <AuthPreview />
    </div>
  )
}
