import { Share2 } from 'lucide-react'
import { useState } from 'react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/shared/ui/dialog'
import { IconButton } from '@/shared/ui/icon-button'
import { MemberSection } from './MemberSection'
import { ShareLinkSection } from './ShareLinkSection'
import type { Project } from './api'

/**
 * Everything about who else can open a project: invitation links and the members they produced (F4). Creating or
 * revoking a link and changing a role are all owner-only, so the whole dialog is — the service refuses those calls
 * from anybody else anyway, and offering them would promise something that cannot happen.
 */
export function ShareDialog({
  project,
  currentUserId,
  iconOnly = false,
}: {
  project: Project
  currentUserId: string
  /** Where there is no room for the word: the icon, with the word as its name and tooltip. */
  iconOnly?: boolean
}) {
  const [open, setOpen] = useState(false)

  if (project.role !== 'owner') return null

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        {iconOnly ? (
          <IconButton label={messages.share.action} data-testid="project-share">
            <Share2 />
          </IconButton>
        ) : (
          <Button variant="outline" data-testid="project-share">
            <Share2 /> <span className="max-md:sr-only">{messages.share.action}</span>
          </Button>
        )}
      </DialogTrigger>
      <DialogContent className="gap-5 sm:max-w-xl">
        <DialogHeader>
          <DialogTitle className="line-clamp-2 break-words">{messages.share.title(project.name)}</DialogTitle>
          <DialogDescription>{messages.share.description}</DialogDescription>
        </DialogHeader>
        <ShareLinkSection projectId={project.id} open={open} />
        <MemberSection projectId={project.id} open={open} currentUserId={currentUserId} />
      </DialogContent>
    </Dialog>
  )
}
