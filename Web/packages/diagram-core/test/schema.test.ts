// Targeted checks for Pydantic behaviours that are easy to get wrong in a zod port.
import { describe, expect, it } from 'vitest'
import { emptyClassDiagram, lintClass, lintUseCase, type ClassDiagram } from '../src'

const diagramWith = (classes: ClassDiagram['classes'], extra: Partial<ClassDiagram> = {}): unknown => ({
  ...emptyClassDiagram(),
  classes,
  ...extra,
})

const order = (attributes: unknown[] = [], methods: unknown[] = []) => ({
  id: 'c1',
  name: 'Order',
  kind: 'class',
  isAbstract: false,
  attributes,
  methods,
})

const codes = (errors: { code: string }[]) => errors.map((error) => error.code)

describe('schema port', () => {
  it('accepts explicit null for optional fields like Pydantic Optional', () => {
    const errors = lintClass(
      diagramWith([
        order([{ name: 'note', type: 'String', visibility: 'private', isNullable: null, defaultValue: null }]),
      ] as never),
    )
    expect(errors).toEqual([])
  })

  it('rejects non-boolean flags instead of coercing them (strict mode)', () => {
    const errors = lintClass(
      diagramWith([order([{ name: 'note', type: 'String', visibility: 'private', isStatic: 'true' }])] as never),
    )
    expect(codes(errors)).toContain('schema')
  })

  it('reports every forbidden extra key with the key in the path', () => {
    const errors = lintUseCase({
      schemaVersion: '1.2',
      system: { name: 'Shop' },
      actors: [],
      useCases: [],
      relations: [],
      constraints: [],
      junk: 1,
      colour: 'red',
    })
    expect(errors.map((error) => error.path).sort()).toEqual(['usecase.colour', 'usecase.junk'])
  })

  it.each([
    ['1', true],
    ['0..*', true],
    ['1..*', true],
    ['*', true],
    ['3..3', true],
    ['*..1', false],
    ['*..*', false],
    ['3..1', false],
    ['1..', false],
    ['', false],
  ])('multiplicity %j valid=%s', (multiplicity, valid) => {
    const errors = lintClass(
      diagramWith([order(), { ...order(), id: 'c2', name: 'Item' }] as never, {
        relations: [
          {
            id: 'e1',
            type: 'association',
            from: 'c1',
            to: 'c2',
            fromMultiplicity: '1',
            toMultiplicity: multiplicity,
            label: 'items',
          },
        ],
      }),
    )
    expect(codes(errors).includes('schema')).toBe(!valid)
  })

  it('allows void only as a method return type', () => {
    expect(
      lintClass(
        diagramWith([order([], [{ name: 'close', returnType: 'void', visibility: 'public', params: [] }])] as never),
      ),
    ).toEqual([])
    expect(
      codes(lintClass(diagramWith([order([{ name: 'x', type: 'void', visibility: 'private' }])] as never))),
    ).toContain('schema')
  })

  it('keeps the List< quirk: shape passes, lint rejects the type', () => {
    const errors = lintClass(
      diagramWith([order([{ name: 'items', type: 'List<Order', visibility: 'private' }])] as never),
    )
    expect(codes(errors)).toEqual(['unknown-type'])
  })

  it('treats Vietnamese letters as word characters when matching derivation text', () => {
    const derived = { name: 'amount', type: 'decimal', visibility: 'private', isDerived: true }
    const withText = (text: string) =>
      lintClass(
        diagramWith([order([derived])] as never, {
          constraints: [{ id: 'k1', target: 'c1', category: 'derivation', text }],
        }),
      )
    expect(codes(withText('amount = sum of lines'))).toEqual([])
    expect(codes(withText('tổng amount được tính lại'))).toEqual([])
    expect(codes(withText('đamount là tổng'))).toEqual(['derived-undefined'])
  })
})
