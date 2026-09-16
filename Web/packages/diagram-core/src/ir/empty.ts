import { SCHEMA_VERSION } from './constants'
import type { ClassDiagram, UseCaseDiagram } from './schema'

export const emptyUseCaseDiagram = (systemName = 'System'): UseCaseDiagram => ({
  schemaVersion: SCHEMA_VERSION,
  system: { name: systemName },
  actors: [],
  useCases: [],
  relations: [],
  constraints: [],
})

export const emptyClassDiagram = (): ClassDiagram => ({
  schemaVersion: SCHEMA_VERSION,
  classes: [],
  relations: [],
  constraints: [],
})
