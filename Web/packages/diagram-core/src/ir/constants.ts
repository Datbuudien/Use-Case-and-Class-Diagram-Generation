// Mirrors the constants of the IR contract source (models.py). Keep regexes character-for-character identical.

export const SCHEMA_VERSION = '1.2' as const

export const PRIMITIVES: ReadonlySet<string> = new Set([
  'UUID',
  'String',
  'int',
  'long',
  'double',
  'float',
  'decimal',
  'boolean',
  'Date',
  'DateTime',
])

export const ID_RE = {
  actor: /^a\d+$/,
  uc: /^uc\d+$/,
  class: /^c\d+$/,
  ucrel: /^r\d+$/,
  clrel: /^e\d+$/,
  con: /^k\d+$/,
} as const

export const PASCAL = /^[A-Z][A-Za-z0-9]*$/
export const CAMEL = /^[a-z][A-Za-z0-9]*$/
export const UPPER = /^[A-Z][A-Z0-9_]*$/
export const MULT = /^(\d+|\*)(\.\.(\d+|\*))?$/
// Quirk kept on purpose: "(List<)?" and ">?" are independent, so "List<Foo" passes the shape check and is rejected
// later by lint as unknown-type — exactly like the Python source.
export const TYPE_RE = /^(List<)?([A-Z][A-Za-z0-9]*|int|long|double|float|decimal|boolean)>?$/

export const ACTOR_KINDS = ['primary', 'secondary'] as const
export const VISIBILITIES = ['public', 'private', 'protected', 'package'] as const
export const CONSTRAINT_CATEGORIES = [
  'precondition',
  'postcondition',
  'invariant',
  'derivation',
  'uniqueness',
  'authorization',
] as const
export const USECASE_RELATION_TYPES = ['association', 'include', 'extend', 'generalization'] as const
export const CLASSIFIER_KINDS = ['class', 'interface', 'enum'] as const
export const CLASS_RELATION_TYPES = [
  'association',
  'aggregation',
  'composition',
  'inheritance',
  'realization',
  'dependency',
] as const

/** Class relation types that must carry a multiplicity on both ends (lint MULT_REL). */
export const MULTIPLICITY_RELATIONS: ReadonlySet<string> = new Set(['association', 'aggregation', 'composition'])

export type ActorKind = (typeof ACTOR_KINDS)[number]
export type Visibility = (typeof VISIBILITIES)[number]
export type ConstraintCategory = (typeof CONSTRAINT_CATEGORIES)[number]
export type UseCaseRelationType = (typeof USECASE_RELATION_TYPES)[number]
export type ClassifierKind = (typeof CLASSIFIER_KINDS)[number]
export type ClassRelationType = (typeof CLASS_RELATION_TYPES)[number]
