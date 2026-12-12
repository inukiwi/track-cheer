import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import type { GpsPoint, HeartRatePoint, Race, RouteCoordinate } from '../../types/race'
import {
  calculateCumulativeDistances,
  calculateRouteDistanceKm,
  computeRaceMetrics,
  computeRaceMilestones,
  formatDistanceKm,
  formatDuration,
  formatPace,
  formatRelativeTime,
  toEpochMs,
} from '../raceMetrics.ts'

function createLinearRoute(totalKm: number, steps = 20): RouteCoordinate[] {
  // ~111.32 km per degree latitude
  const degPerKm = 1 / 111.32
  const route: RouteCoordinate[] = []
  for (let i = 0; i <= steps; i++) {
    route.push({
      latitude: 52.0 + (totalKm * (i / steps)) * degPerKm,
      longitude: 4.3,
    })
  }
  return route
}

function createLinearGps(
  distanceKm: number,
  paceSecPerKm: number,
  pointCount = 11,
  startMs = 1_700_000_000_000,
): GpsPoint[] {
  const degPerKm = 1 / 111.32
  const points: GpsPoint[] = []
  for (let i = 0; i < pointCount; i++) {
    const fraction = i / (pointCount - 1)
    const dist = distanceKm * fraction
    const ts = Math.round(startMs + dist * paceSecPerKm * 1000)
    points.push([ts, 52.0 + dist * degPerKm, 4.3])
  }
  return points
}

describe('toEpochMs', () => {
  it('converts Unix seconds to milliseconds while preserving millisecond values', () => {
    assert.equal(toEpochMs(1_700_000_000), 1_700_000_000_000)
    assert.equal(toEpochMs(1_700_000_000_000), 1_700_000_000_000)
  })
})

describe('distance calculations', () => {
  it('returns null for routes with fewer than 2 points', () => {
    assert.equal(calculateRouteDistanceKm([]), null)
    assert.equal(calculateRouteDistanceKm([{ latitude: 52.0, longitude: 4.3 }]), null)
  })

  it('calculates planned route distance and cumulative GPS distances accurately', () => {
    const route = createLinearRoute(10)
    const distance = calculateRouteDistanceKm(route)
    assert.ok(distance !== null)
    assert.ok(Math.abs(distance - 10.0) <= 0.1)

    const gps = createLinearGps(5, 300, 6)
    const cumulative = calculateCumulativeDistances(gps)
    assert.equal(cumulative.length, 6)
    assert.equal(cumulative[0], 0)
    assert.ok(Math.abs(cumulative[5]! - 5.0) <= 0.1)
  })
})

describe('computeRaceMetrics', () => {
  it('computes HR, distance, rolling pace, and projected finish when GPX is present', () => {
    const race: Race = {
      uid: 'race-1',
      name: 'City 10K',
      status: 'active',
      route: createLinearRoute(10),
    }
    const gps = createLinearGps(5, 300, 11) // 5 km at 5:00/km => 25:00 elapsed
    const hr: HeartRatePoint[] = [
      [1_700_000_000_000, 150],
      [1_700_000_600_000, 160],
      [1_700_001_500_000, 170],
    ]

    const metrics = computeRaceMetrics(race, gps, hr)

    assert.equal(metrics.currentHeartRate, 170)
    assert.equal(metrics.averageHeartRate, 160)
    assert.ok(Math.abs(metrics.distanceCoveredKm - 5.0) <= 0.1)
    assert.equal(metrics.plannedDistanceKm, 10)
    assert.equal(metrics.progressPct, 50)
    assert.ok(metrics.currentPaceSecPerKm !== null)
    assert.ok(Math.abs(metrics.currentPaceSecPerKm - 300) <= 5)
    assert.ok(metrics.projectedTotalMs !== null)
    // Total 10 km at ~300 sec/km => ~3,000,000 ms (50:00)
    assert.ok(Math.abs(metrics.projectedTotalMs - 3_000_000) <= 60_000)
  })

  it('omits projection when GPX route is absent and locks final time when finished', () => {
    const gps = createLinearGps(4, 330, 9)
    const noGpxRace: Race = { uid: 'r2', name: 'Open Run', status: 'active', route: [] }
    const noGpxMetrics = computeRaceMetrics(noGpxRace, gps, [])
    assert.equal(noGpxMetrics.plannedDistanceKm, null)
    assert.equal(noGpxMetrics.projectedTotalMs, null)
    assert.equal(noGpxMetrics.projectedFinishAtMs, null)

    const finishedRace: Race = {
      uid: 'r3',
      name: 'Done',
      status: 'finished',
      route: createLinearRoute(5),
    }
    const finishedMetrics = computeRaceMetrics(finishedRace, gps, [])
    assert.equal(finishedMetrics.projectedTotalMs, finishedMetrics.elapsedMs)
    assert.equal(finishedMetrics.projectedFinishAtMs, gps[gps.length - 1]![0])
  })
})

describe('computeRaceMilestones', () => {
  it('generates adaptive splits, halfway, and finish with interpolated times and ETAs', () => {
    const race: Race = {
      uid: 'marathon-1',
      name: 'Spring Marathon',
      status: 'active',
      route: createLinearRoute(42.2, 50),
    }
    const gps = createLinearGps(12, 300, 25) // 12 km at 5:00/km
    const metrics = computeRaceMetrics(race, gps, [])
    const milestones = computeRaceMilestones(race, gps, metrics)

    assert.equal(milestones[0]?.label, 'Start')
    assert.equal(milestones[0]?.status, 'reached')

    const split5 = milestones.find((m) => m.id === 'split-5')
    assert.ok(split5)
    assert.equal(split5.status, 'reached')
    assert.ok(split5.elapsedMs !== null && Math.abs(split5.elapsedMs - 1_500_000) <= 25_000)
    assert.ok(split5.splitPaceSecPerKm !== null && Math.abs(split5.splitPaceSecPerKm - 300) <= 5)

    const half = milestones.find((m) => m.kind === 'halfway')
    assert.ok(half)
    assert.equal(half.label, 'Half Marathon')
    assert.equal(half.distanceKm, 21.1)
    assert.equal(half.status, 'upcoming')
    assert.ok(half.elapsedMs !== null && half.clockTimeMs !== null)

    const finish = milestones[milestones.length - 1]
    assert.equal(finish?.kind, 'finish')
    assert.equal(finish?.status, 'upcoming')
    assert.ok(finish?.elapsedMs !== null)
  })
})

describe('formatters', () => {
  it('formats distance, pace, duration, and relative timestamps cleanly', () => {
    assert.equal(formatDistanceKm(14.24), '14.2 km')
    assert.equal(formatPace(312), '5:12 /km')
    assert.equal(formatPace(null), '—')
    assert.equal(formatDuration(3_723_000), '1:02:03')
    assert.equal(formatDuration(125_000), '02:05')
    assert.equal(formatRelativeTime(10_000, 15_000), 'Just now')
    assert.equal(formatRelativeTime(10_000, 35_000), '25s ago')
    assert.equal(formatRelativeTime(10_000, 190_000), '3m ago')
  })
})
