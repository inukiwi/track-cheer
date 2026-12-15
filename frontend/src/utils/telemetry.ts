import type { GpsPoint, HeartRatePoint } from '../types/race'

function toEpochMs(timestamp: number): number {
  if (!Number.isFinite(timestamp)) return 0
  return timestamp < 1e11 ? timestamp * 1000 : timestamp
}

function mergeSeriesPoints<T extends readonly [number, ...unknown[]]>(
  existing: T[],
  incoming: T[],
): T[] {
  if (incoming.length === 0) return existing

  let prevMs = existing.length > 0 ? toEpochMs(existing[existing.length - 1]![0]) : -Infinity
  let isStrictlyIncreasingAppend = true
  for (const pt of incoming) {
    const ms = toEpochMs(pt[0])
    if (ms <= prevMs) {
      isStrictlyIncreasingAppend = false
      break
    }
    prevMs = ms
  }

  if (isStrictlyIncreasingAppend) {
    return existing.length === 0 ? incoming.slice() : [...existing, ...incoming]
  }

  const byTimestamp = new Map<number, T>()
  for (const pt of existing) {
    byTimestamp.set(pt[0], pt)
  }
  for (const pt of incoming) {
    byTimestamp.set(pt[0], pt)
  }
  return Array.from(byTimestamp.values()).sort((a, b) => toEpochMs(a[0]) - toEpochMs(b[0]))
}

/**
 * Deduplicates GPS/HR telemetry by raw timestamp (last-write-wins) and sorts chronologically.
 */
export function sortAndNormalizeTelemetry(
  rawGps: GpsPoint[],
  rawHr: HeartRatePoint[],
): { gps: GpsPoint[]; hr: HeartRatePoint[] } {
  return {
    gps: mergeSeriesPoints([], rawGps),
    hr: mergeSeriesPoints([], rawHr),
  }
}

/**
 * Merges incoming GPS points into an existing chronological array, preserving order and
 * deduplicating by raw timestamp.
 */
export function mergeGpsPoints(existing: GpsPoint[], incoming: GpsPoint[]): GpsPoint[] {
  return mergeSeriesPoints(existing, incoming)
}

/**
 * Merges incoming heart-rate points into an existing chronological array, preserving order and
 * deduplicating by raw timestamp.
 */
export function mergeHrPoints(
  existing: HeartRatePoint[],
  incoming: HeartRatePoint[],
): HeartRatePoint[] {
  return mergeSeriesPoints(existing, incoming)
}

/**
 * Returns the latest raw timestamp from a chronologically sorted telemetry series, or null.
 */
export function getLatestRawTimestamp(
  points: readonly (GpsPoint | HeartRatePoint)[],
): number | null {
  return points.length > 0 ? points[points.length - 1]![0] : null
}
