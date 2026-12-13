import type { Race } from '../types/race'

export type RaceRouteLocation =
  | { name: 'race'; params: { username: string; slug: string } }
  | { name: 'race-by-uid'; params: { uid: string } }

/**
 * Builds the primary lowercase /user/:username/race/:slug route location,
 * falling back to /race/:uid when username or slug metadata is unavailable.
 */
export function getRaceRoute(
  race: Pick<Race, 'uid' | 'slug' | 'username'>,
  fallbackUsername?: string | null,
): RaceRouteLocation {
  const rawUsername = race.username || fallbackUsername
  const normalizedUsername = rawUsername?.trim().toLowerCase()
  const normalizedSlug = race.slug?.trim().toLowerCase()

  if (normalizedUsername && normalizedSlug) {
    return {
      name: 'race',
      params: {
        username: normalizedUsername,
        slug: normalizedSlug,
      },
    }
  }

  return {
    name: 'race-by-uid',
    params: { uid: race.uid },
  }
}

/**
 * Parses an ISO scheduled start timestamp into a valid Date, or returns null when absent/invalid.
 */
export function parseScheduledStart(isoString: string | null | undefined): Date | null {
  if (!isoString) return null
  const ms = Date.parse(isoString)
  return Number.isFinite(ms) ? new Date(ms) : null
}

/**
 * Combines a local calendar date and local wall-clock time (hours/minutes) into a single Date.
 */
export function combineLocalDateAndTime(date: Date | null, time: Date | null): Date | null {
  if (!date || !time || Number.isNaN(date.getTime()) || Number.isNaN(time.getTime())) {
    return null
  }
  return new Date(
    date.getFullYear(),
    date.getMonth(),
    date.getDate(),
    time.getHours(),
    time.getMinutes(),
    0,
    0,
  )
}

/**
 * Combines a local date and local time into a UTC ISO-8601 string, or null if either is missing.
 */
export function toScheduledStartIso(date: Date | null, time: Date | null): string | null {
  return combineLocalDateAndTime(date, time)?.toISOString() ?? null
}

/**
 * Formats a local Date's calendar date in the user's locale, or '' when absent/invalid.
 */
export function formatScheduledDate(date: Date | null): string {
  if (!date || Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date)
}

/**
 * Formats a local Date's wall-clock time in the user's locale, or '' when absent/invalid.
 */
export function formatScheduledTime(date: Date | null): string {
  if (!date || Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat(undefined, { timeStyle: 'short' }).format(date)
}

/**
 * Formats an ISO scheduled start timestamp in the user's locale, or '' when absent/invalid.
 */
export function formatScheduledStart(isoString: string | null | undefined): string {
  const date = parseScheduledStart(isoString)
  if (!date) return ''
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

/**
 * Formats a human-readable countdown until targetMs relative to nowMs,
 * returning null when targetMs is in the past or non-finite.
 */
export function formatCountdown(targetMs: number, nowMs: number): string | null {
  if (!Number.isFinite(targetMs) || !Number.isFinite(nowMs) || targetMs <= nowMs) {
    return null
  }
  const totalMinutes = Math.floor((targetMs - nowMs) / 60_000)
  if (totalMinutes < 1) {
    return 'Starting soon'
  }
  if (totalMinutes < 60) {
    return `in ${totalMinutes}m`
  }
  const totalHours = Math.floor(totalMinutes / 60)
  const mins = totalMinutes % 60
  if (totalHours < 24) {
    return mins > 0 ? `in ${totalHours}h ${mins}m` : `in ${totalHours}h`
  }
  const days = Math.floor(totalHours / 24)
  const hours = totalHours % 24
  return hours > 0 ? `in ${days}d ${hours}h` : `in ${days}d`
}
