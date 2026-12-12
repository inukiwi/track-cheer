import type {
  GpsPoint,
  HeartRatePoint,
  Race,
  RaceMetrics,
  RaceMilestone,
  RaceMilestoneKind,
  RouteCoordinate,
} from '../types/race'

const MIN_VALID_PACE_SEC_PER_KM = 90
const MAX_VALID_PACE_SEC_PER_KM = 1800
const MIN_DISTANCE_FOR_PACE_KM = 0.05
const ROLLING_WINDOW_PRIMARY_MS = 60_000
const ROLLING_WINDOW_FALLBACK_MS = 180_000

/**
 * Normalizes a Unix timestamp (seconds or milliseconds) to epoch milliseconds.
 */
export function toEpochMs(timestamp: number): number {
  if (!Number.isFinite(timestamp)) return 0
  return timestamp < 1e11 ? timestamp * 1000 : timestamp
}

/**
 * Computes the great-circle Haversine distance in kilometers between two coordinates.
 */
export function haversineKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180
  const earthRadiusKm = 6371
  const dLat = toRad(lat2 - lat1)
  const dLon = toRad(lon2 - lon1)
  const rLat1 = toRad(lat1)
  const rLat2 = toRad(lat2)

  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.sin(dLon / 2) * Math.sin(dLon / 2) * Math.cos(rLat1) * Math.cos(rLat2)

  return earthRadiusKm * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a))
}

/**
 * Computes total planned GPX route distance in kilometers rounded to 1 decimal place.
 */
export function calculateRouteDistanceKm(route: RouteCoordinate[]): number | null {
  if (!route || route.length < 2) return null

  let totalKm = 0
  for (let i = 0; i < route.length - 1; i++) {
    const p1 = route[i]
    const p2 = route[i + 1]
    if (!p1 || !p2) continue
    totalKm += haversineKm(p1.latitude, p1.longitude, p2.latitude, p2.longitude)
  }
  return Math.round(totalKm * 10) / 10
}

/**
 * Computes cumulative distance in kilometers for each GPS point in chronological order.
 */
export function calculateCumulativeDistances(gpsPoints: GpsPoint[]): number[] {
  if (gpsPoints.length === 0) return []
  const cumulative: number[] = [0]
  let runningTotal = 0

  for (let i = 1; i < gpsPoints.length; i++) {
    const prev = gpsPoints[i - 1]!
    const curr = gpsPoints[i]!
    runningTotal += haversineKm(prev[1], prev[2], curr[1], curr[2])
    cumulative.push(runningTotal)
  }

  return cumulative
}

function validatePace(paceSecPerKm: number): number | null {
  if (
    !Number.isFinite(paceSecPerKm) ||
    paceSecPerKm < MIN_VALID_PACE_SEC_PER_KM ||
    paceSecPerKm > MAX_VALID_PACE_SEC_PER_KM
  ) {
    return null
  }
  return Math.round(paceSecPerKm)
}

function findWindowPace(
  gpsPoints: GpsPoint[],
  cumulativeKm: number[],
  windowMs: number,
): number | null {
  const lastIdx = gpsPoints.length - 1
  const lastPoint = gpsPoints[lastIdx]!
  const lastMs = toEpochMs(lastPoint[0])
  const lastDistKm = cumulativeKm[lastIdx]!

  let anchorIdx = -1
  for (let i = lastIdx - 1; i >= 0; i--) {
    const ptMs = toEpochMs(gpsPoints[i]![0])
    const elapsedMs = lastMs - ptMs
    const distKm = lastDistKm - cumulativeKm[i]!
    if (elapsedMs >= windowMs && distKm >= MIN_DISTANCE_FOR_PACE_KM) {
      anchorIdx = i
      break
    }
    if (elapsedMs > windowMs && distKm < MIN_DISTANCE_FOR_PACE_KM) {
      // Continue slightly further back until minimum distance is met within this pass
      continue
    }
  }

  if (anchorIdx === -1) return null

  const deltaMs = lastMs - toEpochMs(gpsPoints[anchorIdx]![0])
  const deltaKm = lastDistKm - cumulativeKm[anchorIdx]!
  if (deltaMs <= 0 || deltaKm < MIN_DISTANCE_FOR_PACE_KM) return null

  return validatePace(deltaMs / 1000 / deltaKm)
}

/**
 * Computes rolling current pace (sec/km) over a recent time/distance window to smooth GPS jitter.
 */
export function calculateCurrentPaceSecPerKm(
  gpsPoints: GpsPoint[],
  cumulativeKm: number[],
): number | null {
  if (gpsPoints.length < 2 || cumulativeKm.length !== gpsPoints.length) return null

  const primary = findWindowPace(gpsPoints, cumulativeKm, ROLLING_WINDOW_PRIMARY_MS)
  if (primary !== null) return primary

  const fallback = findWindowPace(gpsPoints, cumulativeKm, ROLLING_WINDOW_FALLBACK_MS)
  if (fallback !== null) return fallback

  const firstMs = toEpochMs(gpsPoints[0]![0])
  const lastMs = toEpochMs(gpsPoints[gpsPoints.length - 1]![0])
  const totalDistKm = cumulativeKm[cumulativeKm.length - 1]!
  const totalElapsedMs = lastMs - firstMs
  if (totalElapsedMs <= 0 || totalDistKm < MIN_DISTANCE_FOR_PACE_KM) return null

  return validatePace(totalElapsedMs / 1000 / totalDistKm)
}

function getEffectiveProjectionPace(
  currentPaceSecPerKm: number | null,
  averagePaceSecPerKm: number | null,
): number | null {
  if (currentPaceSecPerKm !== null && averagePaceSecPerKm !== null) {
    return 0.4 * currentPaceSecPerKm + 0.6 * averagePaceSecPerKm
  }
  return currentPaceSecPerKm ?? averagePaceSecPerKm
}

/**
 * Computes live supporter metrics from race metadata, GPS points, and heart rate series.
 */
export function computeRaceMetrics(
  race: Race,
  gpsPoints: GpsPoint[],
  hrPoints: HeartRatePoint[],
): RaceMetrics {
  const currentHeartRate = hrPoints.length > 0 ? hrPoints[hrPoints.length - 1]![1] : null
  const averageHeartRate =
    hrPoints.length > 0
      ? Math.round(hrPoints.reduce((sum, pt) => sum + pt[1], 0) / hrPoints.length)
      : null

  const cumulativeKm = calculateCumulativeDistances(gpsPoints)
  const distanceCoveredKm = cumulativeKm[cumulativeKm.length - 1] ?? 0
  const plannedDistanceKm = calculateRouteDistanceKm(race.route)
  const progressPct =
    plannedDistanceKm !== null && plannedDistanceKm > 0
      ? Math.min(100, Math.max(0, Math.round((distanceCoveredKm / plannedDistanceKm) * 100)))
      : null

  const elapsedMs =
    gpsPoints.length >= 2
      ? Math.max(0, toEpochMs(gpsPoints[gpsPoints.length - 1]![0]) - toEpochMs(gpsPoints[0]![0]))
      : null

  const averagePaceSecPerKm =
    elapsedMs !== null && elapsedMs > 0 && distanceCoveredKm >= MIN_DISTANCE_FOR_PACE_KM
      ? validatePace(elapsedMs / 1000 / distanceCoveredKm)
      : null

  const currentPaceSecPerKm = calculateCurrentPaceSecPerKm(gpsPoints, cumulativeKm)
  const effectivePace = getEffectiveProjectionPace(currentPaceSecPerKm, averagePaceSecPerKm)

  let projectedTotalMs: number | null = null
  let projectedFinishAtMs: number | null = null

  if (race.status === 'finished') {
    projectedTotalMs = elapsedMs
    projectedFinishAtMs =
      gpsPoints.length > 0 ? toEpochMs(gpsPoints[gpsPoints.length - 1]![0]) : null
  } else if (
    plannedDistanceKm !== null &&
    plannedDistanceKm > 0 &&
    effectivePace !== null &&
    elapsedMs !== null &&
    gpsPoints.length > 0
  ) {
    const remainingKm = Math.max(0, plannedDistanceKm - distanceCoveredKm)
    const remainingMs = remainingKm * effectivePace * 1000
    projectedTotalMs = Math.round(elapsedMs + remainingMs)
    projectedFinishAtMs = Math.round(
      toEpochMs(gpsPoints[gpsPoints.length - 1]![0]) + remainingMs,
    )
  }

  return {
    currentHeartRate,
    averageHeartRate,
    distanceCoveredKm,
    plannedDistanceKm,
    progressPct,
    currentPaceSecPerKm,
    averagePaceSecPerKm,
    elapsedMs,
    projectedTotalMs,
    projectedFinishAtMs,
  }
}

interface CandidateMilestone {
  id: string
  label: string
  distanceKm: number
  kind: RaceMilestoneKind
}

function interpolateCrossingMs(
  gpsPoints: GpsPoint[],
  cumulativeKm: number[],
  targetKm: number,
): number | null {
  if (gpsPoints.length < 2) return null
  for (let i = 1; i < cumulativeKm.length; i++) {
    const dPrev = cumulativeKm[i - 1]!
    const dCurr = cumulativeKm[i]!
    if (dCurr >= targetKm) {
      const tPrev = toEpochMs(gpsPoints[i - 1]![0])
      const tCurr = toEpochMs(gpsPoints[i]![0])
      const span = dCurr - dPrev
      if (span <= 0) return tCurr
      const fraction = Math.min(1, Math.max(0, (targetKm - dPrev) / span))
      return Math.round(tPrev + fraction * (tCurr - tPrev))
    }
  }
  return null
}

/**
 * Auto-derives chronological race milestones (Start, adaptive splits, Halfway, Finish)
 * with interpolated split times/paces for reached milestones and ETAs for upcoming ones.
 */
export function computeRaceMilestones(
  race: Race,
  gpsPoints: GpsPoint[],
  metrics: RaceMetrics,
): RaceMilestone[] {
  const { plannedDistanceKm, distanceCoveredKm } = metrics
  if (plannedDistanceKm === null && gpsPoints.length === 0) return []

  const candidates: CandidateMilestone[] = [
    { id: 'start', label: 'Start', distanceKm: 0, kind: 'start' },
  ]

  let splitStepKm: number
  if (plannedDistanceKm !== null) {
    if (plannedDistanceKm <= 6) splitStepKm = 1
    else if (plannedDistanceKm <= 12) splitStepKm = 2
    else splitStepKm = 5
  } else {
    splitStepKm = distanceCoveredKm < 5 ? 1 : 5
  }

  const targetMaxKm =
    plannedDistanceKm !== null ? plannedDistanceKm - 0.25 : distanceCoveredKm + 0.001

  for (let dist = splitStepKm; dist < targetMaxKm; dist += splitStepKm) {
    candidates.push({
      id: `split-${dist}`,
      label: `${dist} km`,
      distanceKm: dist,
      kind: 'split',
    })
  }

  if (plannedDistanceKm !== null && plannedDistanceKm >= 4) {
    const isMarathonRange = plannedDistanceKm >= 40 && plannedDistanceKm <= 44
    const halfwayKm = isMarathonRange ? 21.1 : Math.round((plannedDistanceKm / 2) * 10) / 10
    const halfwayLabel = isMarathonRange ? 'Half Marathon' : 'Halfway'
    const nearbySplit = candidates.find(
      (c) => c.kind === 'split' && Math.abs(c.distanceKm - halfwayKm) < 0.5,
    )
    if (nearbySplit) {
      nearbySplit.label = `${nearbySplit.label} · ${halfwayLabel}`
      nearbySplit.kind = 'halfway'
    } else {
      candidates.push({
        id: 'halfway',
        label: halfwayLabel,
        distanceKm: halfwayKm,
        kind: 'halfway',
      })
    }
  }

  if (plannedDistanceKm !== null && plannedDistanceKm > 0) {
    candidates.push({
      id: 'finish',
      label: 'Finish',
      distanceKm: plannedDistanceKm,
      kind: 'finish',
    })
  } else if (race.status === 'finished' && distanceCoveredKm > 0) {
    candidates.push({
      id: 'finish',
      label: 'Finish',
      distanceKm: Math.round(distanceCoveredKm * 10) / 10,
      kind: 'finish',
    })
  }

  candidates.sort((a, b) => a.distanceKm - b.distanceKm)

  const cumulativeKm = calculateCumulativeDistances(gpsPoints)
  const startMs = gpsPoints.length > 0 ? toEpochMs(gpsPoints[0]![0]) : null
  const lastGpsMs = gpsPoints.length > 0 ? toEpochMs(gpsPoints[gpsPoints.length - 1]![0]) : null
  const effectivePace = getEffectiveProjectionPace(
    metrics.currentPaceSecPerKm,
    metrics.averagePaceSecPerKm,
  )

  const milestones: RaceMilestone[] = []
  let prevReachedDistKm = 0
  let prevReachedElapsedMs = 0

  for (const candidate of candidates) {
    if (candidate.kind === 'start') {
      const reached = gpsPoints.length > 0
      milestones.push({
        ...candidate,
        status: reached ? 'reached' : 'upcoming',
        elapsedMs: reached ? 0 : null,
        clockTimeMs: reached ? startMs : null,
        splitPaceSecPerKm: null,
      })
      continue
    }

    const isReached =
      (candidate.kind === 'finish' && race.status === 'finished' && gpsPoints.length > 0) ||
      (gpsPoints.length >= 2 && distanceCoveredKm >= candidate.distanceKm)

    if (isReached) {
      const crossingMs =
        candidate.kind === 'finish' && race.status === 'finished'
          ? lastGpsMs
          : interpolateCrossingMs(gpsPoints, cumulativeKm, candidate.distanceKm)
      const elapsedMs =
        crossingMs !== null && startMs !== null ? Math.max(0, crossingMs - startMs) : null

      let splitPaceSecPerKm: number | null = null
      const segmentDistKm = candidate.distanceKm - prevReachedDistKm
      if (elapsedMs !== null && segmentDistKm >= MIN_DISTANCE_FOR_PACE_KM) {
        const segmentElapsedSec = (elapsedMs - prevReachedElapsedMs) / 1000
        if (segmentElapsedSec > 0) {
          splitPaceSecPerKm = validatePace(segmentElapsedSec / segmentDistKm)
        }
      }

      if (elapsedMs !== null) {
        prevReachedDistKm = candidate.distanceKm
        prevReachedElapsedMs = elapsedMs
      }

      milestones.push({
        ...candidate,
        status: 'reached',
        elapsedMs,
        clockTimeMs: crossingMs,
        splitPaceSecPerKm,
      })
    } else {
      let estElapsedMs: number | null = null
      let estClockMs: number | null = null
      if (
        metrics.elapsedMs !== null &&
        lastGpsMs !== null &&
        effectivePace !== null &&
        candidate.distanceKm > distanceCoveredKm
      ) {
        const deltaMs = (candidate.distanceKm - distanceCoveredKm) * effectivePace * 1000
        estElapsedMs = Math.round(metrics.elapsedMs + deltaMs)
        estClockMs = Math.round(lastGpsMs + deltaMs)
      }

      milestones.push({
        ...candidate,
        status: 'upcoming',
        elapsedMs: estElapsedMs,
        clockTimeMs: estClockMs,
        splitPaceSecPerKm: null,
      })
    }
  }

  return milestones
}

/**
 * Formats distance in kilometers with one decimal place.
 */
export function formatDistanceKm(km: number | null): string {
  if (km === null || !Number.isFinite(km)) return '—'
  return `${km.toFixed(1)} km`
}

/**
 * Formats pace in seconds/km as "M:SS /km".
 */
export function formatPace(secPerKm: number | null): string {
  if (secPerKm === null || !Number.isFinite(secPerKm) || secPerKm <= 0) return '—'
  const rounded = Math.round(secPerKm)
  const mins = Math.floor(rounded / 60)
  const secs = rounded % 60
  return `${mins}:${String(secs).padStart(2, '0')} /km`
}

/**
 * Formats a duration in milliseconds as "H:MM:SS" or "MM:SS".
 */
export function formatDuration(ms: number | null): string {
  if (ms === null || !Number.isFinite(ms) || ms < 0) return '—'
  const totalSeconds = Math.round(ms / 1000)
  const hours = Math.floor(totalSeconds / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const seconds = totalSeconds % 60

  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
  }
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
}

/**
 * Formats an epoch millisecond timestamp to local wall-clock time.
 */
export function formatClockTime(ms: number | null, includeSeconds = false): string {
  if (ms === null || !Number.isFinite(ms)) return '—'
  return new Intl.DateTimeFormat(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    ...(includeSeconds ? { second: '2-digit' } : {}),
  }).format(new Date(ms))
}

/**
 * Formats a timestamp relative to now (e.g. "Just now", "14s ago", "3m ago").
 */
export function formatRelativeTime(timestampMs: number | null, nowMs: number): string {
  if (timestampMs === null || !Number.isFinite(timestampMs)) return 'No updates yet'
  const diffSeconds = Math.max(0, Math.floor((nowMs - timestampMs) / 1000))
  if (diffSeconds < 10) return 'Just now'
  if (diffSeconds < 60) return `${diffSeconds}s ago`
  const diffMinutes = Math.floor(diffSeconds / 60)
  if (diffMinutes < 60) return `${diffMinutes}m ago`
  const diffHours = Math.floor(diffMinutes / 60)
  if (diffHours < 24) return `${diffHours}h ago`
  const diffDays = Math.floor(diffHours / 24)
  return `${diffDays}d ago`
}
