import { Eye, EyeOff } from 'lucide-react'
import { useState, type ComponentProps } from 'react'
import { messages } from '@/messages/vi'
import { cn } from '@/shared/lib/utils'
import { Input } from './input'

/** A password field with an eye button to check what was typed; the button never submits the form. */
export function PasswordInput({ className, ...props }: Omit<ComponentProps<'input'>, 'type'>) {
  const [visible, setVisible] = useState(false)
  const label = visible ? messages.auth.hidePassword : messages.auth.showPassword
  return (
    <div className="relative">
      <Input {...props} type={visible ? 'text' : 'password'} className={cn('pr-10', className)} />
      <button
        type="button"
        aria-label={label}
        title={label}
        aria-pressed={visible}
        onClick={() => setVisible(!visible)}
        className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/50 absolute inset-y-0 right-0 flex w-10 items-center justify-center rounded-r-lg transition-colors outline-none focus-visible:ring-3"
      >
        {visible ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
      </button>
    </div>
  )
}
