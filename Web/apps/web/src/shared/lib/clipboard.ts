/**
 * Puts text on the clipboard, and says whether it worked. The Clipboard API is missing outside a secure context and
 * can be refused by permission, so the caller has to be able to tell the user to copy by hand rather than pretend
 * a share link was copied when it was not.
 */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}
