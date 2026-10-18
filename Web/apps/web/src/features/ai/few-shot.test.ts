import { describe, expect, it } from 'vitest'
import { FEW_SHOT_EXAMPLES } from './few-shot'

// Read where they live (vite.config.ts allows ml/schema/samples under Vitest), never copied.
const files = import.meta.glob<Record<string, unknown>>('../../../../../../ml/schema/samples/*.json', {
  eager: true,
  import: 'default',
})
const read = (name: string): Record<string, unknown> => {
  const entry = Object.entries(files).find(([file]) => file.endsWith(`/${name}`))
  if (!entry) throw new Error(`${name} not found in ml/schema/samples`)
  return entry[1]
}

describe('the examples menu', () => {
  it('offers exactly the few-shot samples of the dataset, with their requirements as they are', () => {
    const manifest = read('split_manifest.json') as { few_shot: string[]; test_seed: string[] }
    expect(FEW_SHOT_EXAMPLES.map((example) => example.id)).toEqual(manifest.few_shot)
    for (const example of FEW_SHOT_EXAMPLES) {
      const sample = read(`${example.id}.json`)
      expect(example).toEqual({
        id: example.id,
        domain: sample.domain,
        language: sample.language,
        requirements: sample.requirements,
      })
    }
    // Test seeds must stay unseen: none of them may be offered.
    expect(FEW_SHOT_EXAMPLES.some((example) => manifest.test_seed.includes(example.id))).toBe(false)
  })
})
