import { describe, expect, it } from 'vitest'
import { formatAttribute, formatMethod, stereotypeOf } from '../../src'

describe('class member lines', () => {
  it('formats attributes like the dataset visualiser', () => {
    expect(formatAttribute({ name: 'title', type: 'String', visibility: 'private' })).toEqual({
      text: '- title: String',
      isStatic: false,
    })
    expect(
      formatAttribute({ name: 'total', type: 'decimal', visibility: 'public', isDerived: true, isNullable: true }),
    ).toEqual({ text: '+ /total: decimal?', isStatic: false })
    expect(
      formatAttribute({ name: 'MAX', type: 'int', visibility: 'protected', isStatic: true, defaultValue: '5' }),
    ).toEqual({ text: '# MAX: int = 5', isStatic: true })
    expect(formatAttribute({ name: 'code', type: 'String', visibility: 'package', defaultValue: null }).text).toBe(
      '~ code: String',
    )
  })

  it('formats methods with nullable parameters', () => {
    expect(
      formatMethod({
        name: 'find',
        returnType: 'List<Book>',
        visibility: 'public',
        isStatic: true,
        params: [
          { name: 'title', type: 'String' },
          { name: 'year', type: 'int', isNullable: true },
        ],
      }),
    ).toEqual({ text: '+ find(title: String, year: int?): List<Book>', isStatic: true })
    expect(formatMethod({ name: 'close', returnType: 'void', visibility: 'private', params: [] }).text).toBe(
      '- close(): void',
    )
  })

  it('names stereotypes', () => {
    expect(stereotypeOf('interface')).toBe('«interface»')
    expect(stereotypeOf('enum')).toBe('«enumeration»')
    expect(stereotypeOf('class')).toBeUndefined()
  })
})
