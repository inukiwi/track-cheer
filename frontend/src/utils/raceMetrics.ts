import type {
  GpsPoint,
  HeartRatePoint,
  Race,
  RaceMetrics,
  RaceMilestone,
  RaceMilestoneKind,
  RaceStartDetection,
  RouteCoordinate,
} from '../types/race'

const MIN_VALID_PACE_SEC_PER_KM = 90
const MAX_VALID_PACE_SEC_PER_KM = 1800
const MIN_DISTANCE_FOR_PACE_KM = 0.05
const ROLLING_WINDOW_PRIMARY_MS = 60_000
const ROLLING_WINDOW_FALLBACK_MS = 180_000

const MAX_PLAUSIBLE_SPEED_MPS = 15.0
const GLITCH_MIN_JUMP_M = 40.0
const ROUTE_CORRIDOR_M = 65.0
const START_ZONE_ALONG_M = 50.0
const MIN_START_SPEED_MPS = 1.1
const CREEP_SPEED_MPS = 0.8
const BACKTRACK_SPEED_MPS = 1.0
const KINEMATIC_CONFIRM_DISP_M = 120.0
const ROUTE_CONFIRM_ADVANCE_M = 120.0
const SESSION_GAP_MS = 30 * 60 * 1000
const SPARSE_CHORD_MIN_DT_S = 60.0
const SPARSE_CHORD_MIN_SEG_M = 80.0
const WARMUP_START_PAUSE_RESET_MS = 45_000
const ROUTE_APPROACH_GUARD_M = 300.0
const METERS_PER_DEGREE_LAT = 111_320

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

function haversineM(lat1: number, lon1: number, lat2: number, lon2: number): number {
  return haversineKm(lat1, lon1, lat2, lon2) * 1000
}

interface CleanGpsPoint {
  origIdx: number
  ms: number
  lat: number
  lon: number
  relocated?: boolean
}

interface RoutePrefixSegment {
  lat1: number
  lon1: number
  lat2: number
  lon2: number
  segM: number
  cumM: number
}

interface RouteStartPrefix {
  totalM: number
  prefixMaxM: number
  cosLat: number
  segs: RoutePrefixSegment[]
  start: RouteCoordinate
}

function pointDistanceM(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  return haversineM(a.lat, a.lon, b.lat, b.lon)
}

function buildCleanGpsPoints(gpsPoints: GpsPoint[]): CleanGpsPoint[] {
  const dedup: CleanGpsPoint[] = []
  for (let idx = 0; idx < gpsPoints.length; idx++) {
    const pt = gpsPoints[idx]!
    const ms = toEpochMs(pt[0])
    if (dedup.length > 0 && ms <= dedup[dedup.length - 1]!.ms) {
      continue
    }
    dedup.push({ origIdx: idx, ms, lat: pt[1], lon: pt[2] })
  }
  if (dedup.length <= 1) return dedup

  const valid: CleanGpsPoint[] = []
  const n = dedup.length
  let i = 0

  while (i < n) {
    const curr = dedup[i]!
    if (valid.length === 0) {
      if (n >= 3) {
        const p1 = dedup[1]!
        const p2 = dedup[2]!
        const dt01 = (p1.ms - curr.ms) / 1000
        const d01 = pointDistanceM(curr, p1)
        const dt12 = (p2.ms - p1.ms) / 1000
        const d12 = pointDistanceM(p1, p2)
        const d02 = pointDistanceM(curr, p2)
        if (
          dt01 > 0 &&
          d01 > 50 &&
          d01 / dt01 > MAX_PLAUSIBLE_SPEED_MPS &&
          dt12 > 0 &&
          d12 / dt12 <= MAX_PLAUSIBLE_SPEED_MPS &&
          d02 > 0.5 * d01
        ) {
          i += 1
          continue
        }
      }
      valid.push(curr)
      i += 1
      continue
    }

    const prev = valid[valid.length - 1]!
    const dt = (curr.ms - prev.ms) / 1000
    const dist = pointDistanceM(prev, curr)
    const spd = dt > 0 ? dist / dt : Number.POSITIVE_INFINITY

    let spiked = false
    if (dist > GLITCH_MIN_JUMP_M) {
      for (const look of [1, 2] as const) {
        if (i + look < n) {
          const nxt = dedup[i + look]!
          const prevBack = dedup[i + look - 1]!
          const dPrevNext = pointDistanceM(prev, nxt)
          const dtBack = (nxt.ms - prevBack.ms) / 1000
          const dBack = pointDistanceM(prevBack, nxt)
          const spdBack = dtBack > 0 ? dBack / dtBack : Number.POSITIVE_INFINITY
          if (
            dPrevNext < 0.25 * dist &&
            (spd > MAX_PLAUSIBLE_SPEED_MPS || spdBack > MAX_PLAUSIBLE_SPEED_MPS)
          ) {
            i += look
            spiked = true
            break
          }
        }
      }
    }
    if (spiked) continue

    if (dist > GLITCH_MIN_JUMP_M && spd > MAX_PLAUSIBLE_SPEED_MPS) {
      if (i + 1 < n) {
        const nxt = dedup[i + 1]!
        const dtNext = (nxt.ms - curr.ms) / 1000
        const dCurrNext = pointDistanceM(curr, nxt)
        const dPrevNext = pointDistanceM(prev, nxt)
        if (
          dtNext > 0 &&
          dCurrNext / dtNext <= MAX_PLAUSIBLE_SPEED_MPS &&
          dPrevNext > 0.5 * dist
        ) {
          valid.push({ ...curr, relocated: true })
          i += 1
          continue
        }
      }
      i += 1
      continue
    }

    valid.push(curr)
    i += 1
  }

  return valid
}

function buildRouteStartPrefix(route: RouteCoordinate[]): RouteStartPrefix | null {
  if (!route || route.length < 2) return null

  const segLens: number[] = []
  let totalM = 0
  for (let i = 0; i < route.length - 1; i++) {
    const p1 = route[i]!
    const p2 = route[i + 1]!
    const d = haversineM(p1.latitude, p1.longitude, p2.latitude, p2.longitude)
    segLens.push(d)
    totalM += d
  }
  if (totalM <= 0) return null

  const prefixMaxM = Math.min(
    totalM,
    Math.max(Math.min(totalM, 300), Math.min(totalM * 0.45, 1500)),
  )
  const start = route[0]!
  const cosLat = Math.cos((start.latitude * Math.PI) / 180)
  const segs: RoutePrefixSegment[] = []
  let cum = 0

  for (let i = 0; i < segLens.length; i++) {
    const segM = segLens[i]!
    if (segM > 0) {
      const p1 = route[i]!
      const p2 = route[i + 1]!
      segs.push({
        lat1: p1.latitude,
        lon1: p1.longitude,
        lat2: p2.latitude,
        lon2: p2.longitude,
        segM,
        cumM: cum,
      })
    }
    cum += segM
    if (cum >= prefixMaxM) break
  }

  return {
    totalM,
    prefixMaxM: Math.min(cum, prefixMaxM),
    cosLat,
    segs,
    start,
  }
}

function projectOntoRoutePrefix(
  lat: number,
  lon: number,
  prefix: RouteStartPrefix,
): { along: number; cross: number } {
  let bestD = Number.POSITIVE_INFINITY
  let bestAlong = 0

  for (const seg of prefix.segs) {
    const x2 = (seg.lon2 - seg.lon1) * METERS_PER_DEGREE_LAT * prefix.cosLat
    const y2 = (seg.lat2 - seg.lat1) * METERS_PER_DEGREE_LAT
    const xp = (lon - seg.lon1) * METERS_PER_DEGREE_LAT * prefix.cosLat
    const yp = (lat - seg.lat1) * METERS_PER_DEGREE_LAT
    const denom = x2 * x2 + y2 * y2
    const t = denom > 0 ? Math.max(0, Math.min(1, (xp * x2 + yp * y2) / denom)) : 0
    const d = Math.hypot(xp - t * x2, yp - t * y2)
    if (d < bestD) {
      bestD = d
      bestAlong = seg.cumM + t * seg.segM
    }
  }

  return { along: bestAlong, cross: bestD }
}

function estimatePostSpeed(valid: CleanGpsPoint[], fromIdx: number): number | null {
  let dist = 0
  const t0 = valid[fromIdx]!.ms
  const limit = Math.min(valid.length, fromIdx + 20)

  for (let j = fromIdx + 1; j < limit; j++) {
    const prev = valid[j - 1]!
    const curr = valid[j]!
    if (curr.relocated) break
    const dtS = (curr.ms - prev.ms) / 1000
    if (dtS <= 0 || dtS > 120) break
    dist += pointDistanceM(prev, curr)
    const totalDt = (curr.ms - t0) / 1000
    if (dist >= SPARSE_CHORD_MIN_SEG_M && totalDt >= 15) {
      const spd = dist / totalDt
      if (spd >= MIN_START_SPEED_MPS && spd <= MAX_PLAUSIBLE_SPEED_MPS) {
        return spd
      }
    }
  }

  if (fromIdx + 1 < valid.length) {
    const a = valid[fromIdx]!
    const b = valid[fromIdx + 1]!
    const dtS = (b.ms - a.ms) / 1000
    const d = pointDistanceM(a, b)
    if (dtS > 0) {
      const spd = d / dtS
      if (spd >= MIN_START_SPEED_MPS && spd <= MAX_PLAUSIBLE_SPEED_MPS) {
        return spd
      }
    }
  }

  return null
}

function isValidDepartureSpeed(
  valid: CleanGpsPoint[],
  anchorIdx: number,
  confirmIdx: number,
  metricDistM: number,
): boolean {
  const dtS = (valid[confirmIdx]!.ms - valid[anchorIdx]!.ms) / 1000
  const avgSpd = dtS > 0 ? metricDistM / dtS : 0
  if (avgSpd >= MIN_START_SPEED_MPS) return true

  if (confirmIdx === anchorIdx + 1 && dtS >= SPARSE_CHORD_MIN_DT_S) {
    return estimatePostSpeed(valid, confirmIdx) !== null
  }
  if (confirmIdx > anchorIdx + 1) {
    const a = valid[anchorIdx]!
    const b = valid[anchorIdx + 1]!
    const firstDt = (b.ms - a.ms) / 1000
    const firstSeg = pointDistanceM(a, b)
    if (
      firstDt >= SPARSE_CHORD_MIN_DT_S &&
      firstSeg >= SPARSE_CHORD_MIN_SEG_M &&
      estimatePostSpeed(valid, anchorIdx + 1) !== null
    ) {
      return true
    }
  }
  return false
}

function refineSparseChordStartMs(valid: CleanGpsPoint[], startVidx: number): number {
  if (startVidx + 1 >= valid.length) return valid[startVidx]!.ms
  const a = valid[startVidx]!
  const b = valid[startVidx + 1]!
  const dtS = (b.ms - a.ms) / 1000
  const segM = pointDistanceM(a, b)
  if (
    dtS >= SPARSE_CHORD_MIN_DT_S &&
    segM >= SPARSE_CHORD_MIN_SEG_M &&
    segM / dtS < MIN_START_SPEED_MPS
  ) {
    const vPost = estimatePostSpeed(valid, startVidx + 1)
    if (vPost !== null && vPost > 0) {
      const estMs = b.ms - Math.round((segM / vPost) * 1000)
      return Math.max(a.ms, Math.min(b.ms, estMs))
    }
  }
  return a.ms
}

function detectRouteStart(
  valid: CleanGpsPoint[],
  prefix: RouteStartPrefix,
): RaceStartDetection | null {
  const confirmAdvanceM = Math.min(ROUTE_CONFIRM_ADVANCE_M, prefix.totalM * 0.25)
  const lockAlongM = Math.min(prefix.prefixMaxM * 0.75, 1000)
  const minConfirmPts = valid.length === 2 ? 1 : 2

  let anchorVidx: number | null = null
  let anchorAlong = 0
  let confirmedVidx: number | null = null
  let maxAlongSinceConfirm = 0
  let postAdvancePts = 0
  let locked = false
  let pendingResetAnchor: number | null = null

  for (let i = 0; i < valid.length; i++) {
    const pt = valid[i]!
    if (i > 0 && (pt.ms - valid[i - 1]!.ms >= SESSION_GAP_MS || pt.relocated)) {
      if (!locked) {
        anchorVidx = null
        anchorAlong = 0
        confirmedVidx = null
        postAdvancePts = 0
        pendingResetAnchor = null
      }
    }

    if (locked) break

    const { along, cross } = projectOntoRoutePrefix(pt.lat, pt.lon, prefix)
    if (cross > ROUTE_CORRIDOR_M) continue

    if (confirmedVidx !== null) {
      if (along > maxAlongSinceConfirm) {
        maxAlongSinceConfirm = along
      }
      if (maxAlongSinceConfirm >= lockAlongM) {
        locked = true
        break
      }

      if (along <= START_ZONE_ALONG_M) {
        const pendingAlong =
          pendingResetAnchor !== null
            ? projectOntoRoutePrefix(
                valid[pendingResetAnchor]!.lat,
                valid[pendingResetAnchor]!.lon,
                prefix,
              ).along
            : 0
        if (pendingResetAnchor === null || along <= pendingAlong + 5) {
          pendingResetAnchor = i
          anchorVidx = i
          anchorAlong = along
          postAdvancePts = 0
        } else if (anchorVidx !== null) {
          const anchorPt = valid[anchorVidx]!
          const dtS = (pt.ms - anchorPt.ms) / 1000
          const segM = pointDistanceM(anchorPt, pt)
          if (dtS > 0 && segM / dtS < CREEP_SPEED_MPS) {
            anchorVidx = i
            anchorAlong = along
            postAdvancePts = 0
          }
        }
        if (
          pendingResetAnchor !== null &&
          pt.ms - valid[pendingResetAnchor]!.ms >= WARMUP_START_PAUSE_RESET_MS
        ) {
          confirmedVidx = null
          maxAlongSinceConfirm = 0
        }
        continue
      }
    }

    if (anchorVidx === null) {
      anchorVidx = i
      anchorAlong = along
      postAdvancePts = 0
      continue
    }

    const advance = along - anchorAlong
    const dtFromAnchor = (pt.ms - valid[anchorVidx]!.ms) / 1000
    const dtFromPrev = i > 0 ? (pt.ms - valid[i - 1]!.ms) / 1000 : 0
    const segFromPrev = i > 0 ? pointDistanceM(valid[i - 1]!, pt) : 0
    const prevSpd = dtFromPrev > 0 ? segFromPrev / dtFromPrev : 0

    if (advance <= 5) {
      anchorVidx = i
      anchorAlong = along
      postAdvancePts = 0
      continue
    }

    if (
      advance < confirmAdvanceM &&
      dtFromAnchor > 0 &&
      advance / dtFromAnchor < CREEP_SPEED_MPS &&
      prevSpd < CREEP_SPEED_MPS
    ) {
      anchorVidx = i
      anchorAlong = along
      postAdvancePts = 0
      continue
    }

    if (advance < confirmAdvanceM && dtFromPrev >= 120 && segFromPrev < 40) {
      anchorVidx = i
      anchorAlong = along
      postAdvancePts = 0
      continue
    }

    if (advance >= confirmAdvanceM) {
      if (isValidDepartureSpeed(valid, anchorVidx, i, advance)) {
        postAdvancePts += 1
        if (postAdvancePts >= minConfirmPts) {
          confirmedVidx = anchorVidx
          maxAlongSinceConfirm = along
          pendingResetAnchor = null
          if (maxAlongSinceConfirm >= lockAlongM) {
            locked = true
            break
          }
        }
      } else if (prevSpd < CREEP_SPEED_MPS) {
        anchorVidx = i
        anchorAlong = along
        postAdvancePts = 0
      }
    }
  }

  if (confirmedVidx === null) return null
  return {
    hasStarted: true,
    startIndex: valid[confirmedVidx]!.origIdx,
    startTimeMs: refineSparseChordStartMs(valid, confirmedVidx),
    strategy: 'route',
  }
}

function findFirstKinematicDeparture(
  valid: CleanGpsPoint[],
  startFrom: number,
  backtrackFloor = startFrom,
): { startVidx: number; confirmVidx: number } | null {
  const n = valid.length
  const minConfirmPts = n === 2 ? 1 : 2

  for (let s = startFrom; s < n - 1; s++) {
    let confirmHits = 0
    let firstHit: number | null = null

    for (let k = s + 1; k < n; k++) {
      if (valid[k]!.ms - valid[k - 1]!.ms >= SESSION_GAP_MS || valid[k]!.relocated) {
        break
      }
      const disp = pointDistanceM(valid[s]!, valid[k]!)
      const dtS = (valid[k]!.ms - valid[s]!.ms) / 1000

      if (disp >= KINEMATIC_CONFIRM_DISP_M) {
        if (isValidDepartureSpeed(valid, s, k, disp)) {
          confirmHits += 1
          if (firstHit === null) {
            firstHit = k
          }
          if (confirmHits >= minConfirmPts) {
            let best = firstHit
            while (best > backtrackFloor) {
              const prev = valid[best - 1]!
              const curr = valid[best]!
              const prevDt = (curr.ms - prev.ms) / 1000
              const prevSeg = pointDistanceM(prev, curr)
              const prevSpd = prevDt > 0 ? prevSeg / prevDt : 0
              if (curr.relocated || curr.ms - prev.ms >= SESSION_GAP_MS) {
                break
              }
              if (prevSpd >= BACKTRACK_SPEED_MPS) {
                best -= 1
              } else if (
                prevDt >= SPARSE_CHORD_MIN_DT_S &&
                prevSeg >= SPARSE_CHORD_MIN_SEG_M &&
                best === s + 1
              ) {
                best -= 1
                break
              } else {
                break
              }
            }
            return { startVidx: best, confirmVidx: k }
          }
        }
      } else if (confirmHits > 0) {
        confirmHits = 0
        firstHit = null
      }

      if (dtS > 300 && disp < 40) {
        break
      }
    }
  }

  return null
}

function detectKinematicStart(
  valid: CleanGpsPoint[],
  prefix: RouteStartPrefix | null,
  scheduledStartMs: number | null,
): RaceStartDetection | null {
  if (valid.length < 2) return null

  let candidate = findFirstKinematicDeparture(valid, 0)
  if (candidate === null) return null

  while (candidate !== null) {
    const startVidx = candidate.startVidx
    let cumM = 0
    let pauseStart: number | null = null
    let reanchorAt: number | null = null
    let reanchorFloor = 0
    let sessionGapReanchor = false

    for (let i = startVidx + 1; i < valid.length; i++) {
      const prev = valid[i - 1]!
      const curr = valid[i]!
      const dtMs = curr.ms - prev.ms
      const segM = pointDistanceM(prev, curr)

      if (dtMs >= SESSION_GAP_MS || curr.relocated) {
        if (cumM < 1000) {
          reanchorAt = i
          reanchorFloor = i
          sessionGapReanchor = true
        }
        break
      }

      cumM += segM
      if (cumM > 2500) break

      if (pauseStart === null) {
        pauseStart = i - 1
      }

      const pauseOrigin = valid[pauseStart]!
      if (pointDistanceM(pauseOrigin, curr) <= 30) {
        const pauseDurMs = curr.ms - pauseOrigin.ms
        if (pauseDurMs >= 120_000) {
          const distToOrigin = pointDistanceM(valid[startVidx]!, pauseOrigin)
          const preDurS = Math.max(1, (pauseOrigin.ms - valid[startVidx]!.ms) / 1000)
          const preSpd = cumM / preDurS

          const isReturnWarmup = distToOrigin <= 100 && cumM <= 2500
          const isPreScheduled =
            scheduledStartMs !== null &&
            pauseOrigin.ms < scheduledStartMs - 120_000 &&
            curr.ms >= scheduledStartMs - 180_000
          const isShortWalkWait = cumM <= 1000 && preSpd < 2.0 && pauseDurMs >= 180_000

          if (isReturnWarmup || isPreScheduled || isShortWalkWait) {
            let endP = i
            while (
              endP + 1 < valid.length &&
              pointDistanceM(pauseOrigin, valid[endP + 1]!) <= 30
            ) {
              endP += 1
            }
            if (findFirstKinematicDeparture(valid, endP, pauseStart) !== null) {
              reanchorAt = endP
              reanchorFloor = pauseStart
              break
            }
          }
        }
      } else {
        pauseStart = i
      }
    }

    if (reanchorAt !== null) {
      const nxt = findFirstKinematicDeparture(valid, reanchorAt, reanchorFloor)
      if (nxt !== null) {
        candidate = nxt
        continue
      }
      if (sessionGapReanchor) {
        return null
      }
    }
    break
  }

  const startVidx = candidate.startVidx
  if (prefix !== null) {
    const latest = valid[valid.length - 1]!
    const dLatestR0 = haversineM(
      latest.lat,
      latest.lon,
      prefix.start.latitude,
      prefix.start.longitude,
    )
    const dStartR0 = haversineM(
      valid[startVidx]!.lat,
      valid[startVidx]!.lon,
      prefix.start.latitude,
      prefix.start.longitude,
    )
    if (dLatestR0 <= ROUTE_APPROACH_GUARD_M && dLatestR0 < dStartR0 + 50) {
      return null
    }
  }

  return {
    hasStarted: true,
    startIndex: valid[startVidx]!.origIdx,
    startTimeMs: refineSparseChordStartMs(valid, startVidx),
    strategy: 'kinematic',
  }
}

/**
 * Detects when an athlete actually began racing from chronological GPS telemetry,
 * filtering pre-race corral waiting, GPS drift/glitches, commutes, and warm-ups.
 */
export function detectRaceStart(
  gpsPoints: GpsPoint[],
  route?: RouteCoordinate[] | null,
  scheduledStartAt?: string | null,
): RaceStartDetection {
  const valid = buildCleanGpsPoints(gpsPoints)
  if (valid.length < 2) {
    return { hasStarted: false, startIndex: null, startTimeMs: null, strategy: null }
  }

  const parsedSchedule = scheduledStartAt ? Date.parse(scheduledStartAt) : Number.NaN
  const scheduledStartMs = Number.isFinite(parsedSchedule) ? parsedSchedule : null

  const prefix = route ? buildRouteStartPrefix(route) : null
  if (prefix !== null) {
    const routeResult = detectRouteStart(valid, prefix)
    if (routeResult !== null) return routeResult
  }

  const kinematicResult = detectKinematicStart(valid, prefix, scheduledStartMs)
  if (kinematicResult !== null) return kinematicResult

  return { hasStarted: false, startIndex: null, startTimeMs: null, strategy: null }
}

function sliceRaceGpsPoints(
  gpsPoints: GpsPoint[],
  startIndex: number,
  startTimeMs: number,
): GpsPoint[] {
  const sliced = gpsPoints.slice(Math.max(0, startIndex))
  if (sliced.length === 0) return sliced
  const first = sliced[0]!
  if (toEpochMs(first[0]) !== startTimeMs) {
    return [[startTimeMs, first[1], first[2]], ...sliced.slice(1)]
  }
  return sliced
}

/**
 * Computes live supporter metrics from race metadata, GPS points, and heart rate series.
 */
export function computeRaceMetrics(
  race: Race,
  gpsPoints: GpsPoint[],
  hrPoints: HeartRatePoint[],
): RaceMetrics {
  const start = detectRaceStart(gpsPoints, race.route, race.scheduled_start_at)
  const currentHeartRate = hrPoints.length > 0 ? hrPoints[hrPoints.length - 1]![1] : null
  const plannedDistanceKm = calculateRouteDistanceKm(race.route)

  if (!start.hasStarted || start.startIndex === null || start.startTimeMs === null) {
    return {
      hasStarted: false,
      detectedStartIndex: null,
      detectedStartMs: null,
      currentHeartRate,
      averageHeartRate: null,
      distanceCoveredKm: 0,
      plannedDistanceKm,
      progressPct: plannedDistanceKm !== null && plannedDistanceKm > 0 ? 0 : null,
      currentPaceSecPerKm: null,
      averagePaceSecPerKm: null,
      elapsedMs: null,
      projectedTotalMs: null,
      projectedFinishAtMs: null,
    }
  }

  const raceGps = sliceRaceGpsPoints(gpsPoints, start.startIndex, start.startTimeMs)
  const raceHr = hrPoints.filter((pt) => toEpochMs(pt[0]) >= start.startTimeMs!)
  const averageHeartRate =
    raceHr.length > 0
      ? Math.round(raceHr.reduce((sum, pt) => sum + pt[1], 0) / raceHr.length)
      : null

  const cumulativeKm = calculateCumulativeDistances(raceGps)
  const distanceCoveredKm = cumulativeKm[cumulativeKm.length - 1] ?? 0
  const progressPct =
    plannedDistanceKm !== null && plannedDistanceKm > 0
      ? Math.min(100, Math.max(0, Math.round((distanceCoveredKm / plannedDistanceKm) * 100)))
      : null

  const elapsedMs =
    raceGps.length >= 2
      ? Math.max(0, toEpochMs(raceGps[raceGps.length - 1]![0]) - toEpochMs(raceGps[0]![0]))
      : null

  const averagePaceSecPerKm =
    elapsedMs !== null && elapsedMs > 0 && distanceCoveredKm >= MIN_DISTANCE_FOR_PACE_KM
      ? validatePace(elapsedMs / 1000 / distanceCoveredKm)
      : null

  const currentPaceSecPerKm = calculateCurrentPaceSecPerKm(raceGps, cumulativeKm)
  const effectivePace = getEffectiveProjectionPace(currentPaceSecPerKm, averagePaceSecPerKm)

  let projectedTotalMs: number | null = null
  let projectedFinishAtMs: number | null = null

  if (race.status === 'finished') {
    projectedTotalMs = elapsedMs
    projectedFinishAtMs =
      raceGps.length > 0 ? toEpochMs(raceGps[raceGps.length - 1]![0]) : null
  } else if (
    plannedDistanceKm !== null &&
    plannedDistanceKm > 0 &&
    effectivePace !== null &&
    elapsedMs !== null &&
    raceGps.length > 0
  ) {
    const remainingKm = Math.max(0, plannedDistanceKm - distanceCoveredKm)
    const remainingMs = remainingKm * effectivePace * 1000
    projectedTotalMs = Math.round(elapsedMs + remainingMs)
    projectedFinishAtMs = Math.round(
      toEpochMs(raceGps[raceGps.length - 1]![0]) + remainingMs,
    )
  }

  return {
    hasStarted: true,
    detectedStartIndex: start.startIndex,
    detectedStartMs: start.startTimeMs,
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

  const raceGps =
    metrics.hasStarted && metrics.detectedStartIndex !== null && metrics.detectedStartMs !== null
      ? sliceRaceGpsPoints(gpsPoints, metrics.detectedStartIndex, metrics.detectedStartMs)
      : []

  const cumulativeKm = calculateCumulativeDistances(raceGps)
  const startMs = raceGps.length > 0 ? toEpochMs(raceGps[0]![0]) : null
  const lastGpsMs = raceGps.length > 0 ? toEpochMs(raceGps[raceGps.length - 1]![0]) : null
  const effectivePace = getEffectiveProjectionPace(
    metrics.currentPaceSecPerKm,
    metrics.averagePaceSecPerKm,
  )

  const milestones: RaceMilestone[] = []
  let prevReachedDistKm = 0
  let prevReachedElapsedMs = 0

  for (const candidate of candidates) {
    if (candidate.kind === 'start') {
      const reached = metrics.hasStarted && raceGps.length > 0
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
      (candidate.kind === 'finish' && race.status === 'finished' && raceGps.length > 0) ||
      (raceGps.length >= 2 && distanceCoveredKm >= candidate.distanceKm)

    if (isReached) {
      const crossingMs =
        candidate.kind === 'finish' && race.status === 'finished'
          ? lastGpsMs
          : interpolateCrossingMs(raceGps, cumulativeKm, candidate.distanceKm)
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
