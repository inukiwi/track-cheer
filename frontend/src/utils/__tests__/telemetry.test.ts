import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import {
  getLatestRawTimestamp,
  mergeGpsPoints,
  mergeHrPoints,
  sortAndNormalizeTelemetry,
} from '../telemetry.ts'

describe('telemetry utils', () => {
  it('sorts and deduplicates initial telemetry snapshots chronologically', () => {
    const result = sortAndNormalizeTelemetry(
      [
        [3000, 48.852, 2.352],
        [1000, 48.85, 2.35],
        [2000, 48.851, 2.351],
        [2000, 48.8515, 2.3515],
      ],
      [
        [2000, 150],
        [1000, 145],
        [2000, 152],
      ],
    )

    assert.deepEqual(result.gps, [
      [1000, 48.85, 2.35],
      [2000, 48.8515, 2.3515],
      [3000, 48.852, 2.352],
    ])
    assert.deepEqual(result.hr, [
      [1000, 145],
      [2000, 152],
    ])
  })

  it('appends strictly newer GPS and HR batches in order', () => {
    const existingGps: [number, number, number][] = [
      [1000, 48.85, 2.35],
      [2000, 48.851, 2.351],
    ]
    const mergedGps = mergeGpsPoints(existingGps, [
      [3000, 48.852, 2.352],
      [4000, 48.853, 2.353],
    ])
    assert.deepEqual(mergedGps, [
      [1000, 48.85, 2.35],
      [2000, 48.851, 2.351],
      [3000, 48.852, 2.352],
      [4000, 48.853, 2.353],
    ])
    assert.equal(mergeGpsPoints(existingGps, []), existingGps)

    const existingHr: [number, number][] = [[1000, 140]]
    const mergedHr = mergeHrPoints(existingHr, [
      [2000, 145],
      [3000, 148],
    ])
    assert.deepEqual(mergedHr, [
      [1000, 140],
      [2000, 145],
      [3000, 148],
    ])
  })

  it('inserts out-of-order historical backfills chronologically and deduplicates overlaps', () => {
    const existingGps: [number, number, number][] = [
      [1000, 48.85, 2.35],
      [4000, 48.853, 2.353],
    ]
    const mergedGps = mergeGpsPoints(existingGps, [
      [3000, 48.852, 2.352],
      [2000, 48.851, 2.351],
      [4000, 48.8531, 2.3531],
    ])
    assert.deepEqual(mergedGps, [
      [1000, 48.85, 2.35],
      [2000, 48.851, 2.351],
      [3000, 48.852, 2.352],
      [4000, 48.8531, 2.3531],
    ])

    const existingHr: [number, number][] = [
      [1000, 140],
      [4000, 160],
    ]
    const mergedHr = mergeHrPoints(existingHr, [
      [2000, 145],
      [1000, 141],
    ])
    assert.deepEqual(mergedHr, [
      [1000, 141],
      [2000, 145],
      [4000, 160],
    ])
  })

  it('returns the latest raw timestamp or null for empty series', () => {
    assert.equal(getLatestRawTimestamp([]), null)
    assert.equal(
      getLatestRawTimestamp([
        [1000, 48.85, 2.35],
        [2500, 48.851, 2.351],
      ]),
      2500,
    )
  })
})
