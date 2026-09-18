/**
 * Where to go after signing in. Only a path of this app is accepted: an absolute URL in the query string would let
 * somebody hand out a sign-in link that lands the visitor on another site straight after they typed their password.
 */
export function safeReturnTo(value: string | null): string {
  return value !== null && value.startsWith('/') && !value.startsWith('//') ? value : '/'
}
