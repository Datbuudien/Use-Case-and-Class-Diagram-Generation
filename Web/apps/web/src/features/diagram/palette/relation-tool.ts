import { messages } from '@/messages'
import type { RelationTool } from '../editor-store'

export const relationToolName = (tool: RelationTool): string =>
  tool === 'auto' ? messages.palette.toolAuto : messages.relation[tool]
