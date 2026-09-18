import { messages } from '@/messages/vi'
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
    <div className="flex items-center -space-x-1.5" aria-label={messages.collab.people}>
      {shown.map((peer) => (
        <span
          key={peer.userId}
          title={peer.name}
          data-testid={`presence-${peer.userId}`}
          className="ring-background grid size-6 place-items-center rounded-full text-[10px] font-semibold text-white ring-2"
          style={{ backgroundColor: peer.color }}
        >
          {peer.initials}
        </span>
      ))}
      {hidden > 0 && (
        <span className="ring-background bg-muted text-muted-foreground grid size-6 place-items-center rounded-full text-[10px] font-semibold ring-2">
          +{hidden}
        </span>
      )}
    </div>
  )
}
