import type { DiagramInfo } from '@uml/diagram-core'
import { useReactFlow, useStoreApi } from '@xyflow/react'
import { Download, FileJson, FolderDown, ImageDown, Image as ImageIcon } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { useCollab } from '@/features/collab'
import { messages } from '@/messages/vi'
import { downloadBlob, downloadUrl } from '@/shared/lib/download'
import { Button } from '@/shared/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/shared/ui/dropdown-menu'
import { renderDiagramImage, type ImageFormat } from './export-image'
import { irJsonFile } from './export-json'
import { fileNameFor } from './file-name'
import { projectJsonFile } from './project-file'

export type ExportMenuProps = {
  diagram: DiagramInfo | undefined
  /** Named on the project file and used for its file name; absent in the playground. */
  projectName?: string
}

/** Downloads the open diagram as IR JSON, PNG or SVG, or the whole project as one JSON. All of it in the browser. */
export function ExportMenu({ diagram, projectName }: ExportMenuProps) {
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

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" disabled={!diagram || busy} data-testid="export-menu">
          <Download /> {messages.export.menu}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem data-testid="export-json" onSelect={exportJson}>
          <FileJson /> {messages.export.json}
        </DropdownMenuItem>
        <DropdownMenuItem data-testid="export-project" onSelect={exportProject}>
          <FolderDown /> {messages.export.project}
        </DropdownMenuItem>
        <DropdownMenuItem data-testid="export-png" onSelect={() => void exportImage('png')}>
          <ImageIcon /> {messages.export.png}
        </DropdownMenuItem>
        <DropdownMenuItem data-testid="export-svg" onSelect={() => void exportImage('svg')}>
          <ImageDown /> {messages.export.svg}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
