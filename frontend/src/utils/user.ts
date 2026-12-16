import type { PublicUserProfile, SubscribedRaceSummary, User } from '../types/auth'

export const MAX_USERNAME_LENGTH = 64
export const USERNAME_PATTERN = '[A-Za-z0-9_-]+'
export const RESERVED_USERNAMES = new Set(['me'])

const USERNAME_REGEX = /^[A-Za-z0-9_-]+$/

/**
 * Trims surrounding whitespace from a username while preserving case.
 */
export function normalizeUsername(value: string): string {
  return value.trim()
}

/**
 * Formats a username for lowercase URL paths.
 */
export function formatUsernameForUrl(username: string): string {
  return username.trim().toLowerCase()
}

/**
 * Validates that a username contains only URL-safe characters and meets length bounds.
 * Returns an error message when invalid, or null when valid.
 */
export function validateUsername(value: string): string | null {
  const trimmed = normalizeUsername(value)
  if (!trimmed) {
    return 'Please enter a username'
  }
  if (trimmed.length > MAX_USERNAME_LENGTH) {
    return `Username cannot exceed ${MAX_USERNAME_LENGTH} characters`
  }
  if (!USERNAME_REGEX.test(trimmed)) {
    return 'Username may only contain letters, numbers, hyphens, and underscores'
  }
  if (RESERVED_USERNAMES.has(trimmed.toLowerCase())) {
    return 'This username is reserved'
  }
  return null
}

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

/**
 * Returns up to two uppercase initials from the user's display name or username.
 */
export function getUserInitials(
  user: Pick<User, 'username' | 'display_name'> | null | undefined,
): string {
  const label = getUserDisplayName(user).trim()
  if (!label) return '?'
  const words = label.split(/\s+/).filter(Boolean)
  if (words.length >= 2) {
    return `${words[0]![0] ?? ''}${words[1]![0] ?? ''}`.toUpperCase()
  }
  return label.slice(0, 2).toUpperCase()
}

/**
 * Builds the canonical lowercase /user/:username route location.
 */
export function getUserProfileRoute(username: string): {
  name: 'user-profile'
  params: { username: string }
} {
  return {
    name: 'user-profile',
    params: { username: formatUsernameForUrl(username) },
  }
}

/**
 * Returns the user's active race or practice session from a public profile,
 * preferring the explicit active_session summary and falling back to an active
 * race in the public races list.
 */
export function getActiveSessionFromProfile(
  profile: Pick<PublicUserProfile, 'active_session' | 'races'> | null | undefined,
): SubscribedRaceSummary | null {
  if (!profile) return null
  if (profile.active_session) {
    return profile.active_session
  }
  const activeRace = profile.races.find((race) => race.status === 'active')
  if (!activeRace) return null
  return {
    uid: activeRace.uid,
    slug: activeRace.slug,
    name: activeRace.name,
    session_type: activeRace.session_type ?? 'race',
    status: activeRace.status,
    scheduled_start_at: activeRace.scheduled_start_at ?? null,
  }
}
