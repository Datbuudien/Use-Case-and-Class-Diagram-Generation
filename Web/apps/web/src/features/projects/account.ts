/**
 * How an account is named in the interface: by its email, which people know each other by. The services keep
 * account ids only and look the emails up; when they cannot (the account is gone, the auth service is down), the
 * first block of the id still tells two accounts apart.
 */
export const shortAccount = (userId: string): string => userId.split('-')[0] ?? userId

export const accountName = (userId: string, emails: ReadonlyMap<string, string> = new Map()): string =>
  emails.get(userId) ?? shortAccount(userId)
