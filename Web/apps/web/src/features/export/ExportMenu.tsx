import type { DiagramInfo } from '@uml/diagram-core'
import { useReactFlow, useStoreApi } from '@xyflow/react'
import { Download, FileJson, ImageDown, Image as ImageIcon } from 'lucide-react'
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

export type ExportMenuProps = { diagram: DiagramInfo | undefined }

/** Downloads the open diagram as IR JSON, PNG or SVG. Everything happens in the browser. */
export function ExportMenu({ diagram }: ExportMenuProps) {
  const { doc } = useCollab()
  const flowStore = useStoreApi()
  const { getNodes, getNodesBounds } = useReactFlow()
  const [busy, setBusy] = useState(false)

  const exportJson = () => {
    if (!diagram) return
    const file = irJsonFile(doc, diagram)
    downloadBlob(new Blob([file.text], { type: 'application/json' }), file.fileName)
    if (file.problemCount > 0) toast.warning(messages.export.withProblems(file.fileName, file.problemCount))
    else toast.success(messages.export.done(file.fileName))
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
