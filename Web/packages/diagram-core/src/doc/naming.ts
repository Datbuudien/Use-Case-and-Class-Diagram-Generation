// Name helpers shared by the commands. Lint compares names case-insensitively after trimming.

export const normalizeName = (name: string): string => name.trim().toLowerCase()

/** First `format(n)` (n = 1, 2, …) that no existing name matches, case-insensitively. */
export function uniqueName(existing: Iterable<string>, format: (n: number) => string): string {
  const taken = new Set([...existing].map(normalizeName))
  for (let n = 1; ; n += 1) {
    const candidate = format(n)
    if (!taken.has(normalizeName(candidate))) return candidate
  }
}

/** Like uniqueName but the first candidate has no number: `role`, `role2`, `role3`… */
export const uniqueWithSuffix = (existing: Iterable<string>, base: string): string =>
  uniqueName(existing, (n) => (n === 1 ? base : `${base}${n}`))

/** PascalCase class name → camelCase role/attribute name (`UserRole` → `userRole`). */
export const lowerFirst = (name: string): string => name.charAt(0).toLowerCase() + name.slice(1)

/** Rewrites a type that names `from` exactly or as `List<from>`; any other type is returned unchanged. */
export function renameTypeReference(type: string, from: string, to: string): string {
  if (type === from) return to
  if (type === `List<${from}>`) return `List<${to}>`
  return type
}
