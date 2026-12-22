import { messages } from '@/messages'
import { Avatar } from '@/shared/ui/avatar'
import { uniquePeople, type Peer } from './presence'

/** Beyond this many people the row shows a count instead of growing. */
const SHOWN = 4

/** Who else has this project open. One avatar per person, not per tab. */
export function PresenceAvatars({ peers }: { peers: readonly Peer[] }) {
  const people = uniquePeople(peers)
  if (people.length === 0) return null
  const shown = people.slice(0, SHOWN)
  const hidden = people.length - shown.length

  return (
    <div role="group" className="flex items-center -space-x-1.5" aria-label={messages.collab.people}>
      {shown.map((peer) => (
        <Avatar
          key={peer.userId}
          name={peer.name}
          initials={peer.initials}
          title={peer.name}
          data-testid={`presence-${peer.userId}`}
          className="ring-surface text-white ring-2"
          style={{ backgroundColor: peer.color }}
        />
      ))}
      {hidden > 0 && (
        <span
          title={people
            .slice(SHOWN)
            .map((peer) => peer.name)
            .join(', ')}
          className="ring-surface bg-secondary text-muted-foreground grid size-7 place-items-center rounded-full text-[11px] font-semibold ring-2"
        >
          +{hidden}
        </span>
      )}
    </div>
  )
}
