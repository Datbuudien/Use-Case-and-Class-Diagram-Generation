import { useContext } from 'react'
import { CollabContext, type CollabState } from './collab-context'

export function useCollab(): CollabState {
  const state = useContext(CollabContext)
  if (!state) throw new Error('useCollab must be used inside <CollabProvider>')
  return state
}
