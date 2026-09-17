/** ASCII file name from a diagram name: Vietnamese diacritics removed, words joined by dashes. */
export function fileNameFor(name: string, extension: string): string {
  const slug = name
    .replace(/[đĐ]/g, 'd')
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
  return `${slug || 'diagram'}.${extension}`
}
