// Inspector form fields. Text commits on blur or Enter (Shift+Enter adds a line in multi-line fields) and Esc
// restores the document value; toggles and selects commit immediately. Labels are IR schema field names.
import { Plus } from 'lucide-react'
import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { cn } from '@/shared/lib/utils'
import { Button } from '@/shared/ui/button'
import { Checkbox } from '@/shared/ui/checkbox'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { NativeSelect } from '@/shared/ui/native-select'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'
import { Textarea } from '@/shared/ui/textarea'

const FIELD = 'flex min-w-0 flex-col gap-1'
/** The controls of a panel this narrow are a step smaller than those of a page. */
const CONTROL = 'h-7 rounded-md px-2 text-xs md:text-xs'

/** The name of a field: printed above it, or only for assistive technology where a row of fields explains itself. */
function FieldLabel({ id, hidden, children }: { id: string; hidden?: boolean; children: ReactNode }) {
  return (
    <Label htmlFor={id} className={hidden ? 'sr-only' : 'text-muted-foreground text-xs font-normal'}>
      {children}
    </Label>
  )
}

export type CommitFieldProps = {
  label: string
  /** Keep the label for assistive technology only. */
  hideLabel?: boolean
  value: string
  onCommit: (value: string) => void
  hint?: string | null
  /** id of a <datalist> with suggestions */
  list?: string
  multiline?: boolean
  disabled?: boolean
  placeholder?: string
  /** Start in this field with its text selected: the element was just created and wants its real name. */
  startHere?: boolean
}

export function CommitField({
  label,
  hideLabel,
  value,
  onCommit,
  hint,
  list,
  multiline,
  disabled,
  placeholder,
  startHere,
}: CommitFieldProps) {
  const id = useId()
  const hintId = useId()
  const [draft, setDraft] = useState<string | null>(null)
  const cancelled = useRef(false)
  // While not editing, the field always shows the document value (remote edits, undo).
  const shown = draft ?? value

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !(multiline && event.shiftKey)) {
      event.preventDefault()
      event.currentTarget.blur()
    } else if (event.key === 'Escape') {
      event.preventDefault()
      cancelled.current = true
      event.currentTarget.blur()
    }
  }

  const onBlur = () => {
    const next = draft
    setDraft(null)
    if (cancelled.current) {
      cancelled.current = false
      return
    }
    if (next !== null && next !== value) onCommit(next)
  }

  const common = {
    id,
    value: shown,
    disabled,
    placeholder,
    onKeyDown,
    onBlur,
    title: hideLabel ? `${label}: ${shown}` : undefined,
    'aria-describedby': hint ? hintId : undefined,
  }
  return (
    <div className={FIELD}>
      <FieldLabel id={id} hidden={hideLabel}>
        {label}
      </FieldLabel>
      {multiline ? (
        <Textarea
          {...common}
          rows={3}
          className="min-h-14 rounded-md px-2 py-1.5 text-xs md:text-xs"
          onChange={(event) => setDraft(event.target.value)}
        />
      ) : (
        <Input
          {...common}
          list={list}
          autoFocus={startHere}
          className={cn(CONTROL, hint && 'border-warning/60')}
          onFocus={startHere ? (event) => event.target.select() : undefined}
          onChange={(event) => setDraft(event.target.value)}
        />
      )}
      {/* A naming convention, not an error: the value is kept either way. */}
      {hint && (
        <span id={hintId} className="text-warning text-[11px] leading-snug">
          {hint}
        </span>
      )}
    </div>
  )
}

export type SelectOption = { value: string; label: string }
export type SelectGroup = { label: string; options: readonly SelectOption[] }

export type NativeSelectFieldProps = {
  label: string
  value: string
  /** Flat list of choices, or `groups` when the choices are of more than one kind. */
  options?: readonly SelectOption[]
  groups?: readonly SelectGroup[]
  onChange: (value: string) => void
  disabled?: boolean
  /** One sentence about the chosen value, under the control. */
  hint?: string
  /** Label for a value that is no longer among the choices; without it such a value would silently look like another. */
  unknownLabel?: (value: string) => string
}

/**
 * A `<select>` for a field whose choices are a short, closed list (KI-038: the Radix Select cannot be driven in
 * jsdom, and these are the fields a test has to drive). It keeps a value that has disappeared from the choices
 * visible as a disabled entry rather than showing the first option as if it had been chosen.
 */
export function NativeSelectField({
  label,
  value,
  options,
  groups,
  onChange,
  disabled,
  hint,
  unknownLabel,
}: NativeSelectFieldProps) {
  const id = useId()
  const all = groups ? groups.flatMap((group) => group.options) : (options ?? [])
  const unknown = unknownLabel && !all.some((option) => option.value === value)
  return (
    <div className={FIELD}>
      <FieldLabel id={id}>{label}</FieldLabel>
      <NativeSelect
        id={id}
        value={value}
        disabled={disabled}
        className={cn(CONTROL, 'py-0 pr-7')}
        onChange={(event) => onChange(event.target.value)}
      >
        {unknown && (
          <option value={value} disabled>
            {unknownLabel(value)}
          </option>
        )}
        {groups
          ? groups.map((group) => (
              <optgroup key={group.label} label={group.label}>
                {group.options.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </optgroup>
            ))
          : all.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
      </NativeSelect>
      {hint && <span className="text-muted-foreground text-[11px] leading-snug">{hint}</span>}
    </div>
  )
}

export function SelectField({
  label,
  hideLabel,
  value,
  options,
  onChange,
  disabled,
  shown,
}: {
  label: string
  hideLabel?: boolean
  value: string
  options: readonly SelectOption[]
  onChange: (value: string) => void
  disabled?: boolean
  /** What the closed control shows instead of the label of the chosen option, where there is only room for a sign. */
  shown?: ReactNode
}) {
  const id = useId()
  return (
    <div className={FIELD}>
      <FieldLabel id={id} hidden={hideLabel}>
        {label}
      </FieldLabel>
      <Select value={value} onValueChange={onChange} disabled={disabled}>
        <SelectTrigger
          id={id}
          size="sm"
          title={hideLabel ? `${label}: ${value}` : undefined}
          className={cn(CONTROL, 'w-full', shown !== undefined && 'gap-0.5 px-1.5')}
        >
          {shown === undefined ? <SelectValue /> : <SelectValue>{shown}</SelectValue>}
        </SelectTrigger>
        <SelectContent>
          {options.map((option) => (
            <SelectItem key={option.value} value={option.value} className="text-xs">
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}

export function CheckField({
  label,
  checked,
  onChange,
  disabled,
}: {
  label: string
  checked: boolean
  onChange: (checked: boolean) => void
  disabled?: boolean
}) {
  const id = useId()
  return (
    <div className="flex h-7 items-center gap-1.5">
      <Checkbox id={id} checked={checked} disabled={disabled} onCheckedChange={(state) => onChange(state === true)} />
      <Label htmlFor={id} className="text-xs font-normal">
        {label}
      </Label>
    </div>
  )
}

export type SectionProps = {
  title: string
  count?: number
  /** Adds an entry to the section. */
  onAdd?: () => void
  addLabel?: string
  disabled?: boolean
  children: ReactNode
}

/** One group of the panel: its name, how many entries it has, and the way to add one. */
export function Section({ title, count, onAdd, addLabel, disabled, children }: SectionProps) {
  return (
    <section className="flex flex-col gap-2 border-t pt-3">
      <div className="flex h-6 items-center gap-1.5">
        <h3 className="text-xs font-semibold">{title}</h3>
        {count !== undefined && <span className="text-muted-foreground text-xs tabular-nums">{count}</span>}
        {onAdd && (
          <Button
            type="button"
            variant="ghost"
            size="xs"
            className="text-primary hover:text-primary ml-auto -mr-1"
            disabled={disabled}
            onClick={onAdd}
          >
            <Plus /> {addLabel}
          </Button>
        )}
      </div>
      {children}
    </section>
  )
}
