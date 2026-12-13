import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import {
  combineLocalDateAndTime,
  formatCountdown,
  formatScheduledDate,
  formatScheduledStart,
  formatScheduledTime,
  getRaceRoute,
  parseScheduledStart,
  toScheduledStartIso,
} from '../race.ts'

describe('getRaceRoute', () => {
  it('returns the lowercase user slug route when username and slug are present', () => {
    assert.deepEqual(
      getRaceRoute({
        uid: '1234',
        slug: 'Amsterdam-Marathon',
        username: 'Trail_Runner-1',
      }),
      {
        name: 'race',
        params: {
          username: 'trail_runner-1',
          slug: 'amsterdam-marathon',
        },
      },
    )
  })

  it('uses fallbackUsername when username is absent', () => {
    assert.deepEqual(
      getRaceRoute(
        {
          uid: '1234',
          slug: 'city-10k',
          username: null,
        },
        'Alice_Runner',
      ),
      {
        name: 'race',
        params: {
          username: 'alice_runner',
          slug: 'city-10k',
        },
      },
    )
  })

  it('falls back to race-by-uid when username or slug is missing', () => {
    assert.deepEqual(
      getRaceRoute({
        uid: '1234',
        slug: 'city-10k',
        username: null,
      }),
      {
        name: 'race-by-uid',
        params: { uid: '1234' },
      },
    )
    assert.deepEqual(
      getRaceRoute(
        {
          uid: '1234',
          slug: '',
          username: 'alice',
        },
        'alice',
      ),
      {
        name: 'race-by-uid',
        params: { uid: '1234' },
      },
    )
  })
})

describe('scheduled start helpers', () => {
  it('parses valid ISO timestamps and rejects missing or invalid values', () => {
    const parsed = parseScheduledStart('2026-10-18T07:30:00Z')
    assert.ok(parsed instanceof Date)
    assert.equal(parsed.toISOString(), '2026-10-18T07:30:00.000Z')
    assert.equal(parseScheduledStart(null), null)
    assert.equal(parseScheduledStart(undefined), null)
    assert.equal(parseScheduledStart(''), null)
    assert.equal(parseScheduledStart('not-a-date'), null)
  })

  it('combines local date and time into a normalized Date and ISO string', () => {
    const date = new Date(2026, 9, 18, 0, 0, 0, 0)
    const time = new Date(2026, 0, 1, 9, 45, 32, 500)
    const combined = combineLocalDateAndTime(date, time)
    assert.ok(combined instanceof Date)
    assert.equal(combined.getFullYear(), 2026)
    assert.equal(combined.getMonth(), 9)
    assert.equal(combined.getDate(), 18)
    assert.equal(combined.getHours(), 9)
    assert.equal(combined.getMinutes(), 45)
    assert.equal(combined.getSeconds(), 0)
    assert.equal(combined.getMilliseconds(), 0)
    assert.equal(toScheduledStartIso(date, time), combined.toISOString())

    assert.equal(combineLocalDateAndTime(null, time), null)
    assert.equal(combineLocalDateAndTime(date, null), null)
    assert.equal(toScheduledStartIso(date, null), null)
    assert.equal(combineLocalDateAndTime(new Date('invalid'), time), null)
  })

  it('formats scheduled date, time, and start timestamps and handles invalid input', () => {
    const sample = new Date(2026, 9, 18, 9, 30, 0, 0)
    assert.ok(formatScheduledDate(sample).length > 0)
    assert.ok(formatScheduledTime(sample).length > 0)
    assert.equal(formatScheduledDate(null), '')
    assert.equal(formatScheduledDate(new Date('invalid')), '')
    assert.equal(formatScheduledTime(null), '')
    assert.equal(formatScheduledTime(new Date('invalid')), '')

    const formatted = formatScheduledStart('2026-10-18T07:30:00Z')
    assert.ok(formatted.length > 0)
    assert.equal(formatScheduledStart(null), '')
    assert.equal(formatScheduledStart('invalid'), '')
  })

  it('formats countdowns across past, soon, minutes, hours, and days', () => {
    const now = Date.UTC(2026, 9, 18, 8, 0, 0)
    assert.equal(formatCountdown(now - 60_000, now), null)
    assert.equal(formatCountdown(now, now), null)
    assert.equal(formatCountdown(Number.NaN, now), null)

    assert.equal(formatCountdown(now + 30_000, now), 'Starting soon')
    assert.equal(formatCountdown(now + 59_000, now), 'Starting soon')
    assert.equal(formatCountdown(now + 15 * 60_000, now), 'in 15m')
    assert.equal(formatCountdown(now + 2 * 3_600_000, now), 'in 2h')
    assert.equal(formatCountdown(now + (2 * 60 + 25) * 60_000, now), 'in 2h 25m')
    assert.equal(formatCountdown(now + 48 * 3_600_000, now), 'in 2d')
    assert.equal(formatCountdown(now + 51 * 3_600_000, now), 'in 2d 3h')
  })
})
