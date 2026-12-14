import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import type { GpsPoint, RouteCoordinate } from '../../types/race'
import { detectRaceStart } from '../raceMetrics.ts'

const T0 = 1_700_000_000_000
const DEG_PER_M = 1 / 111_320
const COS_LAT = Math.cos((52.0 * Math.PI) / 180)

function ptN(tSec: number, northM: number, eastM = 0): GpsPoint {
  return [
    T0 + Math.round(tSec * 1000),
    52.0 + northM * DEG_PER_M,
    4.3 + (eastM * DEG_PER_M) / COS_LAT,
  ]
}

function makeLinearRoute(lengthM: number, stepM = 50): RouteCoordinate[] {
  const steps = Math.floor(lengthM / stepM)
  return Array.from({ length: steps + 1 }, (_, i) => ({
    latitude: 52.0 + i * stepM * DEG_PER_M,
    longitude: 4.3,
  }))
}

function makeLoopRoute(perimeterM: number, stepM = 50): RouteCoordinate[] {
  const side = perimeterM / 4
  const n = Math.max(2, Math.floor(side / stepM))
  const pts: RouteCoordinate[] = []
  for (let i = 0; i < n; i++) {
    pts.push({ latitude: 52.0 + (i / n) * side * DEG_PER_M, longitude: 4.3 })
  }
  for (let i = 0; i < n; i++) {
    pts.push({
      latitude: 52.0 + side * DEG_PER_M,
      longitude: 4.3 + ((i / n) * side * DEG_PER_M) / COS_LAT,
    })
  }
  for (let i = 0; i < n; i++) {
    pts.push({
      latitude: 52.0 + (1 - i / n) * side * DEG_PER_M,
      longitude: 4.3 + (side * DEG_PER_M) / COS_LAT,
    })
  }
  for (let i = 0; i <= n; i++) {
    pts.push({
      latitude: 52.0,
      longitude: 4.3 + ((1 - i / n) * side * DEG_PER_M) / COS_LAT,
    })
  }
  return pts
}

function assertTimeRange(ms: number | null, minSec: number, maxSec: number): void {
  assert.ok(ms !== null, 'expected non-null startTimeMs')
  const sec = (ms - T0) / 1000
  assert.ok(sec >= minSec && sec <= maxSec, `expected ${sec}s to be within [${minSec}, ${maxSec}]`)
}

describe('detectRaceStart', () => {
  const route10k = makeLinearRoute(10_000)

  it('handles empty, single-point, immediate linear, and 2-point tracks', () => {
    assert.deepEqual(detectRaceStart([], route10k), {
      hasStarted: false,
      startIndex: null,
      startTimeMs: null,
      strategy: null,
    })
    assert.equal(detectRaceStart([ptN(0, 0)], route10k).hasStarted, false)

    const immediate = Array.from({ length: 11 }, (_, i) => ptN(i * 150, i * 500))
    const resRoute = detectRaceStart(immediate, route10k)
    assert.equal(resRoute.hasStarted, true)
    assert.equal(resRoute.startIndex, 0)
    assertTimeRange(resRoute.startTimeMs, 0, 0)
    assert.equal(resRoute.strategy, 'route')

    const resNoRoute = detectRaceStart(immediate, [])
    assert.equal(resNoRoute.hasStarted, true)
    assert.equal(resNoRoute.startIndex, 0)
    assertTimeRange(resNoRoute.startTimeMs, 0, 0)
    assert.equal(resNoRoute.strategy, 'kinematic')

    const twoPoints = [ptN(0, 0), ptN(50, 150)]
    assert.equal(detectRaceStart(twoPoints, route10k).hasStarted, true)
    assert.equal(detectRaceStart(twoPoints, []).hasStarted, true)
  })

  it('ignores 11+ min corral jitter and detects departure across an RDP start chord (bf6d2040 pattern)', () => {
    const gps: GpsPoint[] = []
    // 11 minutes of stationary corral jitter near start
    for (let i = 0; i < 29; i++) {
      gps.push(ptN(i * 24, (i % 3) * 2, (i % 2) * 2))
    }
    // Departure point at t=680s, then RDP chord covering 236m in 115s (2.05 m/s), then 3.2 m/s
    gps.push(ptN(680, 1))
    gps.push(ptN(795, 237))
    for (let i = 1; i <= 20; i++) {
      gps.push(ptN(795 + i * 5, 237 + i * 16))
    }

    const withRoute = detectRaceStart(gps, route10k)
    assert.equal(withRoute.hasStarted, true)
    assert.equal(withRoute.startIndex, 29)
    assertTimeRange(withRoute.startTimeMs, 680, 680)

    const noRoute = detectRaceStart(gps, [])
    assert.equal(noRoute.hasStarted, true)
    assert.equal(noRoute.startIndex, 29)
    assertTimeRange(noRoute.startTimeMs, 680, 680)
  })

  it('rejects stationary tracks with 1-pt & 2-pt teleport glitches and multi-day gaps (cf4c744e pattern)', () => {
    const gps: GpsPoint[] = []
    for (let i = 0; i < 10; i++) gps.push(ptN(i * 5, (i % 2) * 2))
    gps.push(ptN(50, 475)) // 1-point teleport glitch
    for (let i = 0; i < 10; i++) gps.push(ptN(55 + i * 5, (i % 2) * 2))
    gps.push(ptN(105, 475), ptN(110, 478)) // 2-point teleport glitch
    for (let i = 0; i < 10; i++) gps.push(ptN(115 + i * 5, (i % 2) * 2))
    // Multi-day gap followed by more stationary points
    gps.push(ptN(86_400, 1), ptN(86_415, 3), ptN(86_430, 1))

    assert.equal(detectRaceStart(gps, route10k).hasStarted, false)
    assert.equal(detectRaceStart(gps, []).hasStarted, false)
  })

  it('deduplicates non-increasing timestamps without losing alignment', () => {
    const gps: GpsPoint[] = [
      ptN(0, 0),
      ptN(10, 1),
      ptN(10, 2), // duplicate timestamp
      ptN(10, 1), // duplicate timestamp
      ptN(100, 2),
      ptN(105, 17),
      ptN(110, 32),
      ptN(150, 152),
      ptN(155, 167),
    ]
    const res = detectRaceStart(gps, route10k)
    assert.equal(res.hasStarted, true)
    assert.equal(res.startIndex, 4)
    assertTimeRange(res.startTimeMs, 100, 100)
  })

  it('waits during parking-lot commute toward route[0] and pinpoints departure', () => {
    const gps: GpsPoint[] = []
    // Walk 400m north toward route[0] (t = 0..265s)
    for (let i = 0; i < 54; i++) gps.push(ptN(i * 5, -400 + i * 7.5))
    // Wait 5.5 minutes at route[0] (t = 270..600s)
    for (let i = 0; i < 67; i++) gps.push(ptN(270 + i * 5, (i % 2) * 2))

    // Live check mid-wait: must NOT trigger yet with route
    assert.equal(detectRaceStart(gps, route10k).hasStarted, false)

    // Start running at t = 600s
    for (let i = 1; i <= 60; i++) gps.push(ptN(600 + i * 5, i * 15))

    const withRoute = detectRaceStart(gps, route10k)
    assert.equal(withRoute.hasStarted, true)
    assertTimeRange(withRoute.startTimeMs, 595, 605)

    const withoutRoute = detectRaceStart(gps, [])
    assert.equal(withoutRoute.hasStarted, true)
    assertTimeRange(withoutRoute.startTimeMs, 595, 605)
  })

  it('ignores out-and-back warm-up jogs followed by pre-race waiting (with and without route)', () => {
    const gps: GpsPoint[] = []
    // Warm-up 585m north and back to 0m
    for (let i = 0; i < 40; i++) gps.push(ptN(i * 5, i * 15))
    for (let i = 0; i < 40; i++) gps.push(ptN(200 + i * 5, 585 - i * 15))
    // Stand still for 200s until t = 600s
    for (let i = 0; i <= 40; i++) gps.push(ptN(400 + i * 5, (i % 2) * 2))
    // Actual race starts at t = 600s
    for (let i = 1; i <= 60; i++) gps.push(ptN(600 + i * 5, i * 15))

    const withRoute = detectRaceStart(gps, route10k)
    assert.equal(withRoute.hasStarted, true)
    assertTimeRange(withRoute.startTimeMs, 595, 605)

    const noRoute = detectRaceStart(gps, [])
    assert.equal(noRoute.hasStarted, true)
    assertTimeRange(noRoute.startTimeMs, 595, 605)
  })

  it('never resets start on mid-race stops or post-finish loop walks', () => {
    const gpsMidStop: GpsPoint[] = []
    for (let i = 0; i < 100; i++) gpsMidStop.push(ptN(i * 5, i * 15)) // 0..1485m
    for (let i = 0; i < 48; i++) gpsMidStop.push(ptN(500 + i * 5, 1485 + (i % 2) * 2)) // 4-min stop
    for (let i = 0; i < 100; i++) gpsMidStop.push(ptN(740 + i * 5, 1500 + i * 15))

    assertTimeRange(detectRaceStart(gpsMidStop, route10k).startTimeMs, 0, 5)
    assertTimeRange(detectRaceStart(gpsMidStop, []).startTimeMs, 0, 5)

    // Loop course finishing back at route[0] + walking away
    const loopRoute = makeLoopRoute(4000)
    const gpsLoop: GpsPoint[] = []
    for (let i = 0; i < 20; i++) gpsLoop.push(ptN(i * 5, 0))
    let t = 100
    for (let j = 1; j < loopRoute.length; j++) {
      const prev = loopRoute[j - 1]!
      const curr = loopRoute[j]!
      const dLat = (curr.latitude - prev.latitude) / DEG_PER_M
      const dLon = ((curr.longitude - prev.longitude) / DEG_PER_M) * COS_LAT
      t += Math.hypot(dLat, dLon) / 3.0
      gpsLoop.push([T0 + Math.round(t * 1000), curr.latitude, curr.longitude])
    }
    for (let i = 1; i < 30; i++) {
      t += 5
      gpsLoop.push(ptN(t, i * 8))
    }

    assertTimeRange(detectRaceStart(gpsLoop, loopRoute).startTimeMs, 95, 105)
  })

  it('interpolates startTimeMs when RDP/offline buffering collapses waiting + start into one slow chord', () => {
    const gps: GpsPoint[] = [
      ptN(0, 0),
      ptN(60, 2),
      ptN(120, 1),
      // Athlete waits until ~720s, then runs 300m at ~3.33 m/s arriving at t=810s
      ptN(810, 300),
    ]
    for (let i = 1; i < 20; i++) {
      gps.push(ptN(810 + i * 5, 300 + i * 16.65))
    }

    assertTimeRange(detectRaceStart(gps, route10k).startTimeMs, 710, 730)
    assertTimeRange(detectRaceStart(gps, []).startTimeMs, 710, 730)
  })

  it('handles slow trail starts, slow corral creeping, cold-start outliers, late starts, and off-route runs', () => {
    // Slow trail start at 1.4 m/s after 5-min wait
    const slowTrail: GpsPoint[] = [
      ...Array.from({ length: 31 }, (_, i) => ptN(i * 10, (i % 2) * 2)),
      ...Array.from({ length: 40 }, (_, i) => ptN(300 + (i + 1) * 5, (i + 1) * 7.0)),
    ]
    assertTimeRange(detectRaceStart(slowTrail, route10k).startTimeMs, 295, 305)
    assertTimeRange(detectRaceStart(slowTrail, []).startTimeMs, 295, 305)

    // Corral creeping 100m over 10 min, then running at t=600s
    const creep100: GpsPoint[] = [
      ...Array.from({ length: 61 }, (_, i) => ptN(i * 10, i * (100 / 60))),
      ...Array.from({ length: 40 }, (_, i) => ptN(600 + (i + 1) * 5, 100 + (i + 1) * 15)),
    ]
    assertTimeRange(detectRaceStart(creep100, route10k).startTimeMs, 595, 605)
    assertTimeRange(detectRaceStart(creep100, []).startTimeMs, 595, 605)

    // Corral creeping 150m over 12 min, then running at t=720s
    const creep150: GpsPoint[] = [
      ...Array.from({ length: 73 }, (_, i) => ptN(i * 10, i * (150 / 72))),
      ...Array.from({ length: 40 }, (_, i) => ptN(720 + (i + 1) * 5, 150 + (i + 1) * 15)),
    ]
    assertTimeRange(detectRaceStart(creep150, route10k).startTimeMs, 710, 725)
    assertTimeRange(detectRaceStart(creep150, []).startTimeMs, 710, 725)

    // Cold-start bad fix at gps[0] (800m off)
    const coldStart: GpsPoint[] = [
      ptN(0, 800),
      ...Array.from({ length: 20 }, (_, i) => ptN(5 + i * 5, (i % 2) * 2)),
      ...Array.from({ length: 30 }, (_, i) => ptN(100 + (i + 1) * 5, (i + 1) * 15)),
    ]
    assertTimeRange(detectRaceStart(coldStart, route10k).startTimeMs, 95, 105)
    assertTimeRange(detectRaceStart(coldStart, []).startTimeMs, 95, 105)

    // Late tracking start at km 3 of route
    const lateStart = Array.from({ length: 30 }, (_, i) => ptN(i * 5, 3000 + i * 15))
    const lateRes = detectRaceStart(lateStart, route10k)
    assert.equal(lateRes.hasStarted, true)
    assert.equal(lateRes.strategy, 'kinematic')
    assertTimeRange(lateRes.startTimeMs, 0, 0)

    // Off-route run (South instead of North)
    const offRoute: GpsPoint[] = [
      ...Array.from({ length: 21 }, (_, i) => ptN(i * 5, (i % 2) * 2)),
      ...Array.from({ length: 40 }, (_, i) => ptN(100 + (i + 1) * 5, -(i + 1) * 15)),
    ]
    const offRes = detectRaceStart(offRoute, route10k)
    assert.equal(offRes.hasStarted, true)
    assert.equal(offRes.strategy, 'kinematic')
    assertTimeRange(offRes.startTimeMs, 95, 105)
  })

  it('resets past yesterday test sessions across >=30 min gaps and transitions monotonically in live streaming', () => {
    const yesterdayTest = Array.from({ length: 22 }, (_, i) => ptN(i * 5, i * 15))
    const todayWait = Array.from({ length: 20 }, (_, i) => ptN(86_400 + i * 5, (i % 2) * 2))

    assert.equal(detectRaceStart([...yesterdayTest, ...todayWait], route10k).hasStarted, false)
    assert.equal(detectRaceStart([...yesterdayTest, ...todayWait], []).hasStarted, false)

    const todayRace = Array.from({ length: 40 }, (_, i) => ptN(86_495 + i * 5, i * 15))
    const full = [...yesterdayTest, ...todayWait, ...todayRace]
    assertTimeRange(detectRaceStart(full, route10k).startTimeMs, 86_495, 86_505)
    assertTimeRange(detectRaceStart(full, []).startTimeMs, 86_495, 86_505)

    // Live point-by-point streaming stability check on today's session (and single-session race):
    // once today's race starts, it never flips back to false
    const singleSession = [...todayWait, ...todayRace]
    let startedSeen = false
    let transitions = 0
    let prevStarted = false
    for (let k = 1; k <= singleSession.length; k++) {
      const r = detectRaceStart(singleSession.slice(0, k), route10k)
      if (startedSeen) {
        assert.equal(r.hasStarted, true, `stream fluttered back to false at index ${k - 1}`)
      }
      if (r.hasStarted) startedSeen = true
      if (r.hasStarted !== prevStarted) {
        transitions += 1
        prevStarted = r.hasStarted
      }
    }
    assert.equal(transitions, 1)
  })
})
