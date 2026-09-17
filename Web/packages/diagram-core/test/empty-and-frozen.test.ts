import { createHash } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'
import { emptyClassDiagram, emptyUseCaseDiagram, lintClass, lintUseCase } from '../src'
import { contractSourceDir, SAMPLES_SUBDIR } from './contract/source'

describe('empty diagrams', () => {
  it('are valid and lint-clean', () => {
    expect(lintUseCase(emptyUseCaseDiagram())).toEqual([])
    expect(lintUseCase(emptyUseCaseDiagram('Hệ thống đặt vé'))).toEqual([])
    expect(lintClass(emptyClassDiagram())).toEqual([])
  })

  it('reject a blank system name', () => {
    expect(lintUseCase(emptyUseCaseDiagram('   ')).map((e) => e.code)).toEqual(['schema'])
  })
})

/** json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) — the dataset freeze checksum. */
const canonicalJson = (value: unknown): string => {
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(',')}]`
  if (value !== null && typeof value === 'object') {
    const record = value as Record<string, unknown>
    return `{${Object.keys(record)
      .sort()
      .map((key) => `${JSON.stringify(key)}:${canonicalJson(record[key])}`)
      .join(',')}}`
  }
  return JSON.stringify(value)
}

type FreezeManifest = {
  status: string
  datasetVersion: string
  samples: { id: string; path: string; sha256: string }[]
}

// Sample paths inside the manifest are relative to the manifest's own directory.
const samplesDir = path.join(contractSourceDir(), SAMPLES_SUBDIR)
const manifestFile = path.join(samplesDir, 'freeze_manifest.json')

describe('frozen dataset', () => {
  it('every golden sample matches its frozen semantic checksum', () => {
    expect(existsSync(manifestFile), `${manifestFile} is missing`).toBe(true)
    const manifest = JSON.parse(readFileSync(manifestFile, 'utf8')) as FreezeManifest
    expect(manifest.status).toBe('frozen')
    expect(manifest.samples.length).toBeGreaterThan(0)
    for (const sample of manifest.samples) {
      const content = JSON.parse(readFileSync(path.join(samplesDir, sample.path), 'utf8')) as unknown
      const digest = createHash('sha256').update(canonicalJson(content), 'utf8').digest('hex')
      expect({ id: sample.id, digest }).toEqual({ id: sample.id, digest: sample.sha256 })
    }
  })
})
