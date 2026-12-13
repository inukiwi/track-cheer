import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import {
  buildLocalizedMonthWeeks,
  getLocaleFirstDayOfWeek,
  rotateWeekdays,
} from '../calendar.ts'

describe('getLocaleFirstDayOfWeek', () => {
  it('returns 0 for Sunday-first locales and 1 for Monday-first locales', () => {
    assert.equal(getLocaleFirstDayOfWeek('en-US'), 0)
    assert.equal(getLocaleFirstDayOfWeek('ja-JP'), 0)
    assert.equal(getLocaleFirstDayOfWeek('en-GB'), 1)
    assert.equal(getLocaleFirstDayOfWeek('nl-NL'), 1)
    assert.equal(getLocaleFirstDayOfWeek('nl'), 1)
    assert.equal(getLocaleFirstDayOfWeek('de-DE'), 1)
    assert.equal(getLocaleFirstDayOfWeek('fr-FR'), 1)
  })

  it('falls back to 0 when given an invalid locale tag', () => {
    assert.equal(getLocaleFirstDayOfWeek('not_a_valid_locale_tag!!!'), 0)
  })
})

describe('rotateWeekdays', () => {
  const sundayFirst = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

  it('preserves order for Sunday (0) and shifts correctly for Monday (1) and Saturday (6)', () => {
    assert.deepEqual(rotateWeekdays(sundayFirst, 0), sundayFirst)
    assert.deepEqual(rotateWeekdays(sundayFirst, 1), [
      'Mon',
      'Tue',
      'Wed',
      'Thu',
      'Fri',
      'Sat',
      'Sun',
    ])
    assert.deepEqual(rotateWeekdays(sundayFirst, 6), [
      'Sat',
      'Sun',
      'Mon',
      'Tue',
      'Wed',
      'Thu',
      'Fri',
    ])
  })
})

describe('buildLocalizedMonthWeeks', () => {
  const makeDays = (count: number) => Array.from({ length: count }, (_, i) => i + 1)

  it('aligns December 2026 (starts Tuesday = 2) with Monday first day of week (1)', () => {
    const weeks = buildLocalizedMonthWeeks(makeDays(31), 2, 1)
    assert.equal(weeks.length, 5)
    assert.deepEqual(weeks[0], { leadingEmpty: 1, days: [1, 2, 3, 4, 5, 6], trailingEmpty: 0 })
    assert.deepEqual(weeks[1], { leadingEmpty: 0, days: [7, 8, 9, 10, 11, 12, 13], trailingEmpty: 0 })
    assert.deepEqual(weeks[4], { leadingEmpty: 0, days: [28, 29, 30, 31], trailingEmpty: 3 })
  })

  it('aligns February 2027 (starts Monday = 1, 28 days) with Monday first day of week (1)', () => {
    const weeks = buildLocalizedMonthWeeks(makeDays(28), 1, 1)
    assert.equal(weeks.length, 4)
    assert.deepEqual(weeks[0], { leadingEmpty: 0, days: [1, 2, 3, 4, 5, 6, 7], trailingEmpty: 0 })
    assert.deepEqual(weeks[3], { leadingEmpty: 0, days: [22, 23, 24, 25, 26, 27, 28], trailingEmpty: 0 })
  })

  it('aligns February 2027 (starts Monday = 1, 28 days) with Saturday first day of week (6)', () => {
    const weeks = buildLocalizedMonthWeeks(makeDays(28), 1, 6)
    assert.equal(weeks.length, 5)
    assert.deepEqual(weeks[0], { leadingEmpty: 2, days: [1, 2, 3, 4, 5], trailingEmpty: 0 })
    assert.deepEqual(weeks[4], { leadingEmpty: 0, days: [27, 28], trailingEmpty: 5 })
  })

  it('returns an empty array when given no day cells', () => {
    assert.deepEqual(buildLocalizedMonthWeeks([], 0, 1), [])
  })
})
