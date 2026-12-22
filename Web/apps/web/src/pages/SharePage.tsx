import { CircleAlert } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { useRedeemShare } from '@/features/projects'
import { messages } from '@/messages'
import { BrandMark } from '@/shared/ui/brand-mark'
import { Button } from '@/shared/ui/button'
import { Spinner } from '@/shared/ui/spinner'

/**
 * Where an invitation link lands (F4). The visitor has to be signed in for the membership to belong to an account,
 * which the route guard takes care of: it sends them to the sign-in form and back here afterwards.
 */
export function SharePage() {
  const { token = '' } = useParams()
  const redeem = useRedeemShare()
  const navigate = useNavigate()
  // A share link is opened once, not once per render — and in development every effect runs twice.
  const asked = useRef(false)
  const { mutate } = redeem

  useEffect(() => {
    if (asked.current) return
    asked.current = true
    mutate(token, {
      onSuccess: async (share) => {
        toast.success(messages.redeem.joined(share.projectName, messages.projects.roles[share.role]))
        // `replace`: the back button should not walk into a link that has already been accepted.
        await navigate(`/p/${share.projectId}`, { replace: true })
      },
    })
  }, [mutate, navigate, token])

  return (
    <div className="flex min-h-svh flex-col items-center justify-center gap-6 p-6">
      <BrandMark />
      <main className="bg-card grid w-full max-w-sm justify-items-center gap-4 rounded-xl border p-8 text-center shadow-sm">
        {redeem.isError ? (
          <>
            <CircleAlert aria-hidden className="text-destructive size-8" />
            <div className="grid gap-1.5">
              <h1 className="text-base font-semibold">{messages.redeem.failedTitle}</h1>
              <p role="alert" className="text-muted-foreground text-sm">
                {messages.redeem.failed} {messages.redeem.failedHint}
              </p>
            </div>
            <Button asChild className="w-full" size="lg">
              <Link to="/">{messages.redeem.backToProjects}</Link>
            </Button>
          </>
        ) : (
          <>
            <Spinner className="text-primary size-8" />
            <div className="grid gap-1.5" role="status">
              <h1 className="text-base font-semibold">{messages.redeem.title}</h1>
              <p className="text-muted-foreground text-sm">{messages.redeem.pending}</p>
            </div>
          </>
        )}
      </main>
    </div>
  )
}
