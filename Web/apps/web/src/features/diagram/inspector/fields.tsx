// Inspector form fields. Text commits on blur or Enter (Shift+Enter adds a line in multi-line fields) and Esc
// restores the document value; toggles and selects commit immediately. Labels are IR schema field names.
import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { cn } from '@/shared/lib/utils'
import { Button } from '@/shared/ui/button'
import { Checkbox } from '@/shared/ui/checkbox'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { NativeSelect } from '@/shared/ui/native-select'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'
import { Textarea } from '@/shared/ui/textarea'

export type CommitFieldProps = {
  label: string
  value: string
  onCommit: (value: string) => void
  hint?: string | null
  /** id of a <datalist> with suggestions */
  list?: string
  multiline?: boolean
  disabled?: boolean
  placeholder?: string
}

export function CommitField({
  label,
  value,
  onCommit,
  hint,
  list,
  multiline,
  disabled,
  placeholder,
}: CommitFieldProps) {
  const id = useId()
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
    'aria-invalid': hint ? true : undefined,
  }
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <Label htmlFor={id} className="font-mono text-[11px] text-muted-foreground">
        {label}
      </Label>
      {multiline ? (
        <Textarea
          {...common}
          rows={2}
          className="min-h-12 text-xs"
          onChange={(event) => setDraft(event.target.value)}
        />
      ) : (
        <Input {...common} list={list} className="h-7 text-xs" onChange={(event) => setDraft(event.target.value)} />
      )}
      {hint && <span className="text-[10px] leading-3 text-amber-600">{hint}</span>}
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
    <div className="flex min-w-0 flex-col gap-1">
      <Label htmlFor={id} className="font-mono text-[11px] text-muted-foreground">
        {label}
      </Label>
      <NativeSelect
        id={id}
        value={value}
        disabled={disabled}
        className="h-7 text-xs"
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
      {hint && <span className="text-[10px] leading-3 text-muted-foreground">{hint}</span>}
    </div>
  )
}

export function SelectField({
  label,
  value,
  options,
  onChange,
  disabled,
}: {
  label: string
  value: string
  options: readonly SelectOption[]
  onChange: (value: string) => void
  disabled?: boolean
}) {
  const id = useId()
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <Label htmlFor={id} className="font-mono text-[11px] text-muted-foreground">
        {label}
      </Label>
      <Select value={value} onValueChange={onChange} disabled={disabled}>
        <SelectTrigger id={id} size="sm" className="h-7 w-full text-xs">
          <SelectValue />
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
    <div className="flex items-center gap-1.5">
      <Checkbox id={id} checked={checked} disabled={disabled} onCheckedChange={(state) => onChange(state === true)} />
      <Label htmlFor={id} className="font-mono text-[11px]">
        {label}
      </Label>
    </div>
  )
}

export function Section({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2 border-t pt-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-xs font-semibold">{title}</h3>
        {action}
      </div>
      {children}
    </section>
  )
}

export function IconButton({
  label,
  onClick,
  disabled,
  children,
  className,
}: {
  label: string
  onClick: () => void
  disabled?: boolean
  children: ReactNode
  className?: string
}) {
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon-sm"
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onClick}
      className={cn('size-6', className)}
    >
      {children}
    </Button>
  )
}
