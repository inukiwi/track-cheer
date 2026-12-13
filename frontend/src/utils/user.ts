import type { User } from '../types/auth'

/**
 * Returns the user's trimmed display name, falling back to their username.
 */
export function getUserDisplayName(
  user: Pick<User, 'username' | 'display_name'> | null | undefined,
): string {
  if (!user) return ''
  const displayName = user.display_name?.trim()
  return displayName || user.username
}
