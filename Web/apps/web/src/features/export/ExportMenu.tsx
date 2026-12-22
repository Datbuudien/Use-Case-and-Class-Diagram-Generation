import type { DiagramInfo } from '@uml/diagram-core'
import { useReactFlow, useStoreApi } from '@xyflow/react'
import { Download, FileCode, FileJson, FolderDown, ImageDown, Image as ImageIcon } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { exportPlantUml } from '@/features/ai'
import { useCollab } from '@/features/collab'
import { messages } from '@/messages'
import { errorMessage } from '@/shared/api/error-message'
import { downloadBlob, downloadUrl } from '@/shared/lib/download'
import { Button } from '@/shared/ui/button'
import { Hint } from '@/shared/ui/hint'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/shared/ui/dropdown-menu'
import { Spinner } from '@/shared/ui/spinner'
import { renderDiagramImage, type ImageFormat } from './export-image'
import { irJsonFile } from './export-json'
import { fileNameFor } from './file-name'
import { projectJsonFile } from './project-file'

export type ExportMenuProps = {
  diagram: DiagramInfo | undefined
  /** Named on the project file and used for its file name; absent in the playground. */
  projectName?: string
  /** PlantUML is rendered by the AI service from the project's live document, so it needs a project. */
  projectId?: string
}

/** Downloads the open diagram as IR JSON, PNG or SVG, or the whole project as one JSON. All of it in the browser. */
export function ExportMenu({ diagram, projectName, projectId }: ExportMenuProps) {
  const { doc } = useCollab()
  const flowStore = useStoreApi()
  const { getNodes, getNodesBounds } = useReactFlow()
  const [busy, setBusy] = useState(false)

  const saveJson = (file: { fileName: string; text: string }) =>
    downloadBlob(new Blob([file.text], { type: 'application/json' }), file.fileName)

  const exportJson = () => {
    if (!diagram) return
    const file = irJsonFile(doc, diagram)
    saveJson(file)
    if (file.problemCount > 0) toast.warning(messages.export.withProblems(file.fileName, file.problemCount))
    else toast.success(messages.export.done(file.fileName))
  }

  const exportProject = () => {
    const file = projectJsonFile(doc, projectName)
    saveJson(file)
    toast.success(messages.export.projectDone(file.fileName, file.diagramCount))
  }

  const exportImage = async (format: ImageFormat) => {
    const root = flowStore.getState().domNode
    const nodes = getNodes()
    if (!diagram || !root) return
    if (nodes.every((node) => node.type === 'system')) {
      toast.info(messages.export.empty)
      return
    }
    setBusy(true)
    try {
      const fileName = fileNameFor(diagram.name, format)
      downloadUrl(await renderDiagramImage(root, getNodesBounds(nodes), format), fileName)
      toast.success(messages.export.done(fileName))
    } catch (error) {
      toast.error(messages.export.imageFailed)
      console.error(error)
    } finally {
      setBusy(false)
    }
  }

  const exportPlantUmlFile = async () => {
    if (!diagram || !projectId) return
    setBusy(true)
    try {
      const fileName = fileNameFor(diagram.name, 'puml')
      downloadBlob(new Blob([await exportPlantUml(projectId, diagram.id)], { type: 'text/plain' }), fileName)
      toast.success(messages.export.done(fileName))
    } catch (error) {
      toast.error(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <DropdownMenu>
      <Hint label={messages.export.menu}>
        <DropdownMenuTrigger asChild>
          <Button
            variant="outline"
            size="icon"
            aria-label={messages.export.menu}
            disabled={!diagram || busy}
            data-testid="export-menu"
          >
            {busy ? <Spinner /> : <Download />}
          </Button>
        </DropdownMenuTrigger>
      </Hint>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuLabel>{messages.export.diagramGroup}</DropdownMenuLabel>
        <DropdownMenuItem data-testid="export-json" onSelect={exportJson}>
          <FileJson /> {messages.export.json}
        </DropdownMenuItem>
        <DropdownMenuItem data-testid="export-png" onSelect={() => void exportImage('png')}>
          <ImageIcon /> {messages.export.png}
        </DropdownMenuItem>
        <DropdownMenuItem data-testid="export-svg" onSelect={() => void exportImage('svg')}>
          <ImageDown /> {messages.export.svg}
        </DropdownMenuItem>
        {projectId && (
          <DropdownMenuItem data-testid="export-plantuml" onSelect={() => void exportPlantUmlFile()}>
            <FileCode /> {messages.export.plantuml}
          </DropdownMenuItem>
        )}
        <DropdownMenuSeparator />
        <DropdownMenuItem data-testid="export-project" onSelect={exportProject}>
          <FolderDown /> {messages.export.project}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
