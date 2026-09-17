import { PRIMITIVES, type DiagramSnapshot } from '@uml/diagram-core'

export const TYPE_LIST_ID = 'uml-type-suggestions'
export const RETURN_TYPE_LIST_ID = 'uml-return-type-suggestions'
export const MULTIPLICITY_LIST_ID = 'uml-multiplicity-suggestions'

/** Presets in the order the dataset uses them. */
const MULTIPLICITIES = ['1', '0..*', '0..1', '1..*']

/** Type grammar of the IR: primitives, classifiers of this diagram, and List<…> of either. */
export function Suggestions({ snapshot }: { snapshot: DiagramSnapshot }) {
  const classifierNames = snapshot.nodes.flatMap((node) => (node.nodeType === 'classifier' ? [node.name] : []))
  const types = [...PRIMITIVES, ...classifierNames]
  const withLists = [...types, ...types.map((type) => `List<${type}>`)]
  return (
    <>
      <datalist id={TYPE_LIST_ID}>
        {withLists.map((type) => (
          <option key={type} value={type} />
        ))}
      </datalist>
      <datalist id={RETURN_TYPE_LIST_ID}>
        {['void', ...withLists].map((type) => (
          <option key={type} value={type} />
        ))}
      </datalist>
      <datalist id={MULTIPLICITY_LIST_ID}>
        {MULTIPLICITIES.map((value) => (
          <option key={value} value={value} />
        ))}
      </datalist>
    </>
  )
}
