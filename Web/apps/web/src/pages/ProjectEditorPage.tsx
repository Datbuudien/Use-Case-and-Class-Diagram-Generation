import { useParams } from 'react-router'
import { RouteLoading } from '@/app/RouteLoading'
import { useSession } from '@/features/auth'
import { CollabGate, CollabProblem, CollabProvider } from '@/features/collab'
import { DiagramEditor } from '@/features/diagram'
import { ShareDialog, useProject } from '@/features/projects'
import { errorMessage } from '@/shared/api/error-message'

/** The editor on the shared document of one project. */
export function ProjectEditorPage() {
  const { projectId = '' } = useParams()
  const project = useProject(projectId)
  const session = useSession()

  if (project.isPending) return <RouteLoading />
  if (project.isError) return <CollabProblem message={errorMessage(project.error)} />

  return (
    <CollabProvider
      projectId={projectId}
      mode="remote"
      user={{ id: session.data?.id ?? '', displayName: session.data?.displayName ?? '' }}
    >
      <CollabGate>
        <DiagramEditor
          title={project.data.name}
          projectId={projectId}
          projectName={project.data.name}
          headerActions={<ShareDialog project={project.data} currentUserId={session.data?.id ?? ''} />}
        />
      </CollabGate>
    </CollabProvider>
  )
}
