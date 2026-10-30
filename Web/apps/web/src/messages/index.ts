// The strings of the language chosen for this page load. Import `messages` from here, never from a language file.
import { locale } from '@/shared/lib/locale'
import { en } from './en'
import { vi, type Messages } from './vi'

export type { Messages }

export const messages: Messages = locale === 'en' ? en : vi
