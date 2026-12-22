import { useEffect } from 'react'
import { CollabProvider, useCollab } from '@/features/collab'
import { DiagramEditor, ensureDefaultDiagrams } from '@/features/diagram'
import { messages } from '@/messages'

function PlaygroundEditor() {
  const { doc } = useCollab()
  useEffect(() => ensureDefaultDiagrams(doc), [doc])
  return (
    <DiagramEditor
      title={messages.playground.title}
      titleHint={messages.playground.hint}
      notice={messages.playground.banner}
    />
  )
}

/** Development-only editor on a local document: nothing is sent to a server or stored in the browser. */
export function PlaygroundPage() {
  return (
    <CollabProvider projectId="playground" mode="local">
      <PlaygroundEditor />
    </CollabProvider>
  )
}
