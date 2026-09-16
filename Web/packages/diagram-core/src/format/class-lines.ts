// Text of class compartments, shared by the ClassNode component and layout size estimation so both always agree.
// Same notation as the dataset visualiser: `- /name: Type? = value`, `+ op(p: T?): R`; static is a flag (underlined).
import type { ClassifierKind, Visibility } from '../ir/constants'

export const VISIBILITY_SYMBOL: Readonly<Record<Visibility, string>> = {
  public: '+',
  private: '-',
  protected: '#',
  package: '~',
}

export type MemberLine = { text: string; isStatic: boolean }

export type AttributeLike = {
  name: string
  type: string
  visibility: Visibility
  isStatic?: boolean | null
  isNullable?: boolean | null
  isDerived?: boolean | null
  defaultValue?: string | null
}

export type MethodLike = {
  name: string
  returnType: string
  visibility: Visibility
  isStatic?: boolean | null
  params: readonly { name: string; type: string; isNullable?: boolean | null }[]
}

const nullable = (type: string, isNullable: boolean | null | undefined) => (isNullable ? `${type}?` : type)

export function formatAttribute(attribute: AttributeLike): MemberLine {
  const derived = attribute.isDerived ? '/' : ''
  const value =
    attribute.defaultValue === undefined || attribute.defaultValue === null ? '' : ` = ${attribute.defaultValue}`
  return {
    text: `${VISIBILITY_SYMBOL[attribute.visibility]} ${derived}${attribute.name}: ${nullable(attribute.type, attribute.isNullable)}${value}`,
    isStatic: attribute.isStatic === true,
  }
}

export function formatMethod(method: MethodLike): MemberLine {
  const params = method.params.map((param) => `${param.name}: ${nullable(param.type, param.isNullable)}`).join(', ')
  return {
    text: `${VISIBILITY_SYMBOL[method.visibility]} ${method.name}(${params}): ${method.returnType}`,
    isStatic: method.isStatic === true,
  }
}

export const stereotypeOf = (kind: ClassifierKind): string | undefined =>
  kind === 'interface' ? '«interface»' : kind === 'enum' ? '«enumeration»' : undefined
