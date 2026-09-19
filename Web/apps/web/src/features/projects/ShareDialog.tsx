import { Share2 } from 'lucide-react'
import { useState } from 'react'
import { messages } from '@/messages/vi'
import { Button } from '@/shared/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/shared/ui/dialog'
import { MemberSection } from './MemberSection'
import { ShareLinkSection } from './ShareLinkSection'
import type { Project } from './api'

/**
 * Everything about who else can open a project: invitation links and the members they produced (F4). Creating or
 * revoking a link and changing a role are all owner-only, so the whole dialog is — the service refuses those calls
 * from anybody else anyway, and offering them would promise something that cannot happen.
 */
export function ShareDialog({ project, currentUserId }: { project: Project; currentUserId: string }) {
  const [open, setOpen] = useState(false)

  if (project.role !== 'owner') return null

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="ghost" size="sm" data-testid="project-share">
          <Share2 /> {messages.share.action}
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{messages.share.title(project.name)}</DialogTitle>
          <DialogDescription>{messages.share.description}</DialogDescription>
        </DialogHeader>
        <ShareLinkSection projectId={project.id} open={open} />
        <MemberSection projectId={project.id} open={open} currentUserId={currentUserId} />
      </DialogContent>
    </Dialog>
  )
}
