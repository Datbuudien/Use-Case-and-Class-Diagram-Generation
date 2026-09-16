// Shape validation of IR v1.2 — port of the Pydantic models (strict types, extra keys forbidden).
// Cross-field rules live in lint.ts, exactly like the Python source splits models.py / lint.py.
import { z } from 'zod'
import {
  ACTOR_KINDS,
  CAMEL,
  CLASSIFIER_KINDS,
  CLASS_RELATION_TYPES,
  CONSTRAINT_CATEGORIES,
  ID_RE,
  MULT,
  PASCAL,
  TYPE_RE,
  USECASE_RELATION_TYPES,
  VISIBILITIES,
} from './constants'

/** Pydantic `Optional[X] = None` accepts both a missing key and an explicit null. */
const optional = <T extends z.ZodType>(schema: T) => schema.nullish()

const nonBlank = z.string().refine((value) => value.trim().length > 0, { error: 'must not be blank' })
const idOf = (pattern: RegExp, kind: string) => z.string().regex(pattern, { error: `bad ${kind} id format` })
const typeName = z.string().regex(TYPE_RE, { error: 'type is not a primitive, a ClassName or List<...>' })
const visibility = z.enum(VISIBILITIES)

const multiplicity = z.string().refine(
  (value) => {
    if (!MULT.test(value)) return false
    const separator = value.indexOf('..')
    if (separator < 0) return true
    const low = value.slice(0, separator)
    const high = value.slice(separator + 2)
    return !(low === '*' || (high !== '*' && Number(low) > Number(high)))
  },
  { error: 'bad multiplicity' },
)

export const Constraint = z.strictObject({
  id: idOf(ID_RE.con, 'con'),
  target: z.string(),
  category: z.enum(CONSTRAINT_CATEGORIES),
  text: nonBlank,
})

export const Actor = z.strictObject({
  id: idOf(ID_RE.actor, 'actor'),
  name: nonBlank,
  kind: z.enum(ACTOR_KINDS),
})

export const UseCase = z.strictObject({
  id: idOf(ID_RE.uc, 'uc'),
  name: nonBlank,
  description: nonBlank,
})

export const UseCaseRelation = z.strictObject({
  id: idOf(ID_RE.ucrel, 'ucrel'),
  type: z.enum(USECASE_RELATION_TYPES),
  from: z.string(),
  to: z.string(),
  condition: optional(z.string()),
})

export const UseCaseDiagram = z.strictObject({
  schemaVersion: z.literal('1.2'),
  system: z.strictObject({ name: nonBlank }),
  actors: z.array(Actor),
  useCases: z.array(UseCase),
  relations: z.array(UseCaseRelation),
  constraints: z.array(Constraint),
})

export const Attribute = z.strictObject({
  name: z.string(),
  type: typeName,
  visibility,
  isStatic: optional(z.boolean()),
  isNullable: optional(z.boolean()),
  isDerived: optional(z.boolean()),
  defaultValue: optional(z.string()),
})

export const Param = z.strictObject({
  name: z.string().regex(CAMEL, { error: 'param not camelCase' }),
  type: typeName,
  isNullable: optional(z.boolean()),
})

export const Method = z.strictObject({
  name: z.string().regex(CAMEL, { error: 'method not camelCase' }),
  returnType: z.string().refine((value) => value === 'void' || TYPE_RE.test(value), { error: 'returnType invalid' }),
  visibility,
  isStatic: optional(z.boolean()),
  params: z.array(Param),
})

export const Classifier = z.strictObject({
  id: idOf(ID_RE.class, 'class'),
  name: z.string().regex(PASCAL, { error: 'class name not PascalCase' }),
  kind: z.enum(CLASSIFIER_KINDS),
  isAbstract: z.boolean(),
  attributes: z.array(Attribute),
  methods: z.array(Method),
  literals: optional(z.array(z.string())),
})

export const ClassRelation = z.strictObject({
  id: idOf(ID_RE.clrel, 'clrel'),
  type: z.enum(CLASS_RELATION_TYPES),
  from: z.string(),
  to: z.string(),
  fromMultiplicity: optional(multiplicity),
  toMultiplicity: optional(multiplicity),
  label: optional(nonBlank),
})

export const ClassDiagram = z.strictObject({
  schemaVersion: z.literal('1.2'),
  classes: z.array(Classifier),
  relations: z.array(ClassRelation),
  constraints: z.array(Constraint),
})

export type Constraint = z.infer<typeof Constraint>
export type Actor = z.infer<typeof Actor>
export type UseCase = z.infer<typeof UseCase>
export type UseCaseRelation = z.infer<typeof UseCaseRelation>
export type UseCaseDiagram = z.infer<typeof UseCaseDiagram>
export type Attribute = z.infer<typeof Attribute>
export type Param = z.infer<typeof Param>
export type Method = z.infer<typeof Method>
export type Classifier = z.infer<typeof Classifier>
export type ClassRelation = z.infer<typeof ClassRelation>
export type ClassDiagram = z.infer<typeof ClassDiagram>
