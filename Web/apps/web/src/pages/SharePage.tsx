import { useEffect, useRef } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { useRedeemShare } from '@/features/projects'
import { messages } from '@/messages/vi'
import { Button } from '@/shared/ui/button'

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
    <div className="grid min-h-svh place-items-center p-6">
      <div className="grid max-w-md gap-4 text-center">
        <h1 className="text-lg font-semibold">{messages.redeem.title}</h1>
        {redeem.isError ? (
          <>
            <p role="alert" className="text-destructive">
              {messages.redeem.failed}
            </p>
            <Button asChild variant="outline">
              <Link to="/">{messages.redeem.backToProjects}</Link>
            </Button>
          </>
        ) : (
          <p className="text-muted-foreground">{messages.redeem.pending}</p>
        )}
      </div>
    </div>
  )
}
