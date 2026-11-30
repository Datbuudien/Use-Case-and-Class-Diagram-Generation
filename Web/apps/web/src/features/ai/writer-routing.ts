// Which generate requests go through the requirements writer first. The fine-tuned model was trained on
// requirements of 126–414 words (median about 270); a request of a few words leaves it guessing, so below the limit
// the panel asks clarifying questions and drafts full requirements for the user to review. Edits never do.

export const WRITER_WORD_LIMIT = 80

/** Whitespace-separated words: a Vietnamese syllable counts as one, as in the training statistics. */
export const wordCount = (text: string): number => text.split(/\s+/).filter(Boolean).length

export const isShortRequest = (text: string): boolean => {
  const words = wordCount(text)
  return words > 0 && words < WRITER_WORD_LIMIT
}
