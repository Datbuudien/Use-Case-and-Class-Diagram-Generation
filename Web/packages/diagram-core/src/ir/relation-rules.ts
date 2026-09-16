// Declarative view of which relations the lint rules accept, for the editor (palette, connection checks,
// edge context menu) and for AI output checks. Kept honest by relation-rules.test.ts, which compares
// every rule with lint on generated diagrams.
import type { ClassRelationType, UseCaseRelationType } from './constants'
import type { DiagramType } from './lint'

export type EndpointKind = 'actor' | 'usecase' | 'class' | 'interface' | 'enum'
type Pair = readonly [from: EndpointKind, to: EndpointKind]

export type RelationRule = {
  diagram: DiagramType
  type: UseCaseRelationType | ClassRelationType
  /** Endpoint kinds accepted by lint as (from, to). Self-relations are never allowed. */
  endpoints: readonly Pair[]
  /** Direction used by the distilled dataset when lint accepts both (see canonical form rules). */
  canonical?: Pair
  /** What `from → to` means, used for markers and inspector wording. */
  direction: string
  multiplicity: 'required' | 'forbidden' | 'not-applicable'
  /** Allowed `fromMultiplicity` values on the whole side (composition). */
  wholeMultiplicity?: readonly string[]
  condition: 'required' | 'forbidden' | 'not-applicable'
  /** Dependency towards an enum needs an attribute of that enum type on the source classifier. */
  enumTargetNeedsAttribute?: boolean
  /** Not enforced by lint, but every structural relation in the dataset carries a role label. */
  labelByConvention?: boolean
}

const STRUCTURAL: readonly Pair[] = [
  ['class', 'class'],
  ['class', 'interface'],
  ['interface', 'class'],
  ['interface', 'interface'],
]

export const RELATION_RULES: readonly RelationRule[] = [
  {
    diagram: 'usecase',
    type: 'association',
    endpoints: [
      ['actor', 'usecase'],
      ['usecase', 'actor'],
    ],
    canonical: ['actor', 'usecase'],
    direction: 'actor participates in use case',
    multiplicity: 'not-applicable',
    condition: 'forbidden',
  },
  {
    diagram: 'usecase',
    type: 'include',
    endpoints: [['usecase', 'usecase']],
    direction: 'base use case includes the included use case',
    multiplicity: 'not-applicable',
    condition: 'forbidden',
  },
  {
    diagram: 'usecase',
    type: 'extend',
    endpoints: [['usecase', 'usecase']],
    direction: 'extending use case extends the base use case',
    multiplicity: 'not-applicable',
    condition: 'required',
  },
  {
    diagram: 'usecase',
    type: 'generalization',
    endpoints: [
      ['actor', 'actor'],
      ['usecase', 'usecase'],
    ],
    direction: 'child specialises parent',
    multiplicity: 'not-applicable',
    condition: 'forbidden',
  },
  {
    diagram: 'class',
    type: 'association',
    endpoints: STRUCTURAL,
    direction: 'source knows target (role label names the target end)',
    multiplicity: 'required',
    condition: 'not-applicable',
    labelByConvention: true,
  },
  {
    diagram: 'class',
    type: 'aggregation',
    endpoints: STRUCTURAL,
    direction: 'whole aggregates part',
    multiplicity: 'required',
    condition: 'not-applicable',
    labelByConvention: true,
  },
  {
    diagram: 'class',
    type: 'composition',
    endpoints: STRUCTURAL,
    direction: 'whole owns part',
    multiplicity: 'required',
    wholeMultiplicity: ['1', '0..1'],
    condition: 'not-applicable',
    labelByConvention: true,
  },
  {
    diagram: 'class',
    type: 'inheritance',
    endpoints: [
      ['class', 'class'],
      ['interface', 'interface'],
    ],
    direction: 'child extends parent',
    multiplicity: 'forbidden',
    condition: 'not-applicable',
  },
  {
    diagram: 'class',
    type: 'realization',
    endpoints: [['class', 'interface']],
    direction: 'class implements interface',
    multiplicity: 'forbidden',
    condition: 'not-applicable',
  },
  {
    diagram: 'class',
    type: 'dependency',
    endpoints: [
      ['class', 'class'],
      ['class', 'interface'],
      ['class', 'enum'],
      ['interface', 'class'],
      ['interface', 'interface'],
      ['enum', 'class'],
      ['enum', 'interface'],
    ],
    direction: 'source uses target',
    multiplicity: 'forbidden',
    condition: 'not-applicable',
    enumTargetNeedsAttribute: true,
  },
]

export const relationRule = (diagram: DiagramType, type: string): RelationRule | undefined =>
  RELATION_RULES.find((rule) => rule.diagram === diagram && rule.type === type)

export const isEndpointPairAllowed = (diagram: DiagramType, type: string, from: EndpointKind, to: EndpointKind) =>
  relationRule(diagram, type)?.endpoints.some(([a, b]) => a === from && b === to) ?? false

/** Relation types that may connect the given endpoint kinds, in declaration order. */
export const allowedRelationTypes = (diagram: DiagramType, from: EndpointKind, to: EndpointKind) =>
  RELATION_RULES.filter(
    (rule) => rule.diagram === diagram && rule.endpoints.some(([a, b]) => a === from && b === to),
  ).map((rule) => rule.type)
