/** What the assistant puts in front of the user to decide on or to read closely. */
export const CARD = 'bg-card rounded-lg border p-3'

/** A choice of which several may be on: which diagrams to generate, which suggested answers apply. */
export const CHOICE =
  'focus-visible:ring-ring inline-flex min-h-6 items-center gap-1 rounded-md border px-2 py-0.5 text-left text-xs transition-colors duration-150 outline-none focus-visible:ring-2 disabled:opacity-50'

export const choiceTone = (pressed: boolean) =>
  pressed ? 'border-ai/50 bg-ai-soft text-ai-text' : 'border-input bg-card text-muted-foreground hover:bg-muted'
