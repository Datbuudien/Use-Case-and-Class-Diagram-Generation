/**
 * How a member is named in the interface. The project service keeps account ids and nothing else — there is no
 * endpoint yet that turns an id into a name — so the first block of the id is shown, which is enough to tell two
 * members apart and to read one out loud when inviting somebody.
 */
export const shortAccount = (userId: string): string => userId.split('-')[0] ?? userId
