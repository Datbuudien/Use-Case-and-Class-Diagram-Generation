import { exportDiagram } from '@uml/diagram-core'
import { describe, expect, it } from 'vitest'
import { docFromIr } from '@/test/diagram-fixtures'
import { irJsonFile } from './export-json'
import { fileNameFor } from './file-name'

describe('IR JSON export', () => {
  it('writes the exported IR as indented JSON and counts its lint errors', () => {
    const { doc, diagramId } = docFromIr('class', {
      schemaVersion: '1.2',
      classes: [
        {
          id: 'c1',
          name: 'Book',
          kind: 'class',
          isAbstract: false,
          attributes: [{ name: 'Title', type: 'String', visibility: 'private' }],
          methods: [],
        },
      ],
      relations: [],
      constraints: [],
    })
    const file = irJsonFile(doc, { id: diagramId, name: 'Sơ đồ lớp' })
    expect(file.fileName).toBe('so-do-lop.json')
    expect(file.text.endsWith('}\n')).toBe(true)
    expect(JSON.parse(file.text)).toEqual(exportDiagram(doc, diagramId).ir)
    expect(file.text).toContain('\n  "classes": [\n')
    expect(file.problemCount).toBe(1)
  })
})

describe('export file names', () => {
  it('drops Vietnamese diacritics and punctuation', () => {
    expect(fileNameFor('Đặt vé — Rạp chiếu phim', 'png')).toBe('dat-ve-rap-chieu-phim.png')
    expect(fileNameFor('Use Case', 'svg')).toBe('use-case.svg')
  })

  it('falls back to a generic name', () => {
    expect(fileNameFor(' *** ', 'json')).toBe('diagram.json')
  })
})
