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
