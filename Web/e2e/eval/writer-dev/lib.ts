// The two automatic counts of the W15.1 writer dev set (protocol: Web/docs/measurements/2026-12-02-writer-1.1-dev.md),
// fixed before any run. Both are heuristics over words; they flag candidates, they do not judge a diagram.
//
// (a) Near-duplicate use cases: two use case names of one diagram whose "object" is the same — the words left after
//     lower-casing, removing the generic verbs and the filler words below, and (English) a plural -s.
// (b) Draft rules that need a person without an action bullet: a bullet of the rules section that names a person's
//     action (the families below), where no bullet of any role section names an action of the same family.
import { join } from 'node:path'
import { HERE as SHORT_REQUESTS } from '../short-requests/lib'

export const DEV_DIR = join(SHORT_REQUESTS, '..', 'writer-dev')
export const DEV_REQUESTS_FILE = join(DEV_DIR, 'requests.json')
export const WRITER_VERSIONS = ['writer-1.0', 'writer-1.1'] as const
export type WriterVersion = (typeof WRITER_VERSIONS)[number]

/** Generic verbs removed before names are compared (multi-word ones as whole phrases). */
export const GENERIC_VERBS = [
  'manage',
  'track',
  'update',
  'view',
  'create',
  'edit',
  'maintain',
  'handle',
  'process',
  'monitor',
  'quản lý',
  'theo dõi',
  'cập nhật',
  'xem',
  'tạo',
  'chỉnh sửa',
  'duy trì',
  'xử lý',
  'giám sát',
] as const

/** Filler words removed too. */
export const FILLER_WORDS = [
  'a',
  'an',
  'the',
  'of',
  'for',
  'to',
  'and',
  'or',
  'in',
  'on',
  'at',
  'by',
  'with',
  'from',
  'my',
  'own',
  'their',
  'its',
  'all',
  'các',
  'của',
  'cho',
  'và',
  'hoặc',
  'những',
  'một',
] as const

/** Actions that need a person, by family; a rule and an action bullet match when they share a family. */
export const PERSON_ACTIONS: Record<string, readonly string[]> = {
  approve: ['approv', 'duyệt'],
  reject: ['reject', 'từ chối'],
  grant: ['grant', 'cấp quyền', 'phân quyền'],
  confirm: ['confirm', 'xác nhận'],
  cancel: ['cancel', 'hủy'],
  verify: ['verif', 'xác minh'],
}

/** Lower case, NFC, one spelling of "hủy" (also written "huỷ"), punctuation as spaces. */
export function normalise(text: string): string {
  return text
    .normalize('NFC')
    .toLowerCase()
    .replace(/huỷ/g, 'hủy')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim()
}

const singular = (word: string): string => {
  if (!/^[a-z]+$/.test(word) || word.length <= 3) return word
  if (word.endsWith('ies')) return `${word.slice(0, -3)}y`
  if (/(ss|us|is)$/.test(word)) return word
  if (/(sses|ches|shes|xes)$/.test(word)) return word.slice(0, -2)
  return word.endsWith('s') ? word.slice(0, -1) : word
}

const GENERIC = GENERIC_VERBS.map((verb) => verb.split(' '))
const FILLER = new Set<string>(FILLER_WORDS)

/** What a use case name is about: its words without generic verbs and filler, plural -s dropped. */
export function objectOf(name: string): string {
  const words = normalise(name).split(' ').filter(Boolean)
  const kept: string[] = []
  for (let i = 0; i < words.length;) {
    const phrase = GENERIC.find((verb) => verb.every((part, k) => words[i + k] === part))
    if (phrase) {
      i += phrase.length
      continue
    }
    if (!FILLER.has(words[i]!)) kept.push(singular(words[i]!))
    i++
  }
  return kept.join(' ')
}

export type DuplicateGroup = { object: string; names: string[] }

/** (a) Groups of two or more use case names with the same object, and the number of pairs they make. */
export function nearDuplicates(names: readonly string[]): { pairs: number; groups: DuplicateGroup[] } {
  const byObject = new Map<string, string[]>()
  for (const name of names) {
    const object = objectOf(name)
    if (!object) continue
    byObject.set(object, [...(byObject.get(object) ?? []), name])
  }
  const groups = [...byObject.entries()]
    .filter(([, group]) => group.length > 1)
    .map(([object, group]) => ({ object, names: group }))
  return { pairs: groups.reduce((sum, g) => sum + (g.names.length * (g.names.length - 1)) / 2, 0), groups }
}

export type DraftSections = { roleBullets: string[]; ruleBullets: string[] }

const RULES_HEADING = /business rules|quy tắc nghiệp vụ/i
const BULLET = /^\s*(?:[*•-]|\d+\.)\s+/

/** The bullets of the role sections and of the rules section ("Business Rules:" / "Quy tắc nghiệp vụ:"). */
export function sections(draft: string): DraftSections {
  const roleBullets: string[] = []
  const ruleBullets: string[] = []
  let inRules = false
  for (const line of draft.split(/\r?\n/)) {
    const text = line.trim()
    if (!text) continue
    if (BULLET.test(text)) {
      ;(inRules ? ruleBullets : roleBullets).push(text.replace(BULLET, ''))
    } else if (text.endsWith(':')) {
      inRules = RULES_HEADING.test(text)
    }
  }
  return { roleBullets, ruleBullets }
}

/** The action families a text names: a stem found at the start of a word. */
export function actionFamilies(text: string): string[] {
  const normalised = ` ${normalise(text)}`
  return Object.entries(PERSON_ACTIONS)
    .filter(([, stems]) => stems.some((stem) => normalised.includes(` ${stem}`)))
    .map(([family]) => family)
}

export type MissingAction = { rule: string; families: string[] }

/** (b) Rules that need a person, and those of them whose action no role bullet names. */
export function personRules(draft: string): { rules: number; missing: MissingAction[] } {
  const { roleBullets, ruleBullets } = sections(draft)
  const covered = new Set(roleBullets.flatMap(actionFamilies))
  let rules = 0
  const missing: MissingAction[] = []
  for (const rule of ruleBullets) {
    const families = actionFamilies(rule)
    if (families.length === 0) continue
    rules++
    const uncovered = families.filter((family) => !covered.has(family))
    if (uncovered.length > 0) missing.push({ rule, families: uncovered })
  }
  return { rules, missing }
}
