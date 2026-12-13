interface LocaleWeekInfo {
  firstDay?: number
}

interface LocaleWithWeekInfo extends Intl.Locale {
  getWeekInfo?: () => LocaleWeekInfo
  weekInfo?: LocaleWeekInfo
}

/**
 * Returns the locale's first day of the week in JS Date.getDay() numbering (0 = Sunday .. 6 = Saturday),
 * falling back to 0 (Sunday) if unavailable or invalid.
 */
export function getLocaleFirstDayOfWeek(locale?: string): number {
  const tag = locale ?? (typeof navigator !== 'undefined' ? navigator.language : undefined)
  if (!tag) return 0

  try {
    const loc = new Intl.Locale(tag) as LocaleWithWeekInfo
    const info = typeof loc.getWeekInfo === 'function' ? loc.getWeekInfo() : loc.weekInfo
    const firstDay = info?.firstDay
    if (typeof firstDay === 'number' && Number.isInteger(firstDay) && firstDay >= 1 && firstDay <= 7) {
      return firstDay % 7
    }
  } catch {
    return 0
  }

  return 0
}

/**
 * Rotates a 7-item Sunday-first weekday list so index 0 matches firstDayOfWeek (0..6).
 */
export function rotateWeekdays<T>(weekdays: readonly T[], firstDayOfWeek: number): T[] {
  const shift = ((firstDayOfWeek % 7) + 7) % 7
  return [...weekdays.slice(shift), ...weekdays.slice(0, shift)]
}

export interface CalendarWeekRow<T> {
  leadingEmpty: number
  days: T[]
  trailingEmpty: number
}

/**
 * Groups sequential month day cells into 7-column week rows starting on firstDayOfWeek (0..6).
 */
export function buildLocalizedMonthWeeks<T>(
  dayCells: readonly T[],
  firstWeekdayOfMonth: number,
  firstDayOfWeek: number,
): CalendarWeekRow<T>[] {
  if (dayCells.length === 0) return []

  const firstWeekday = ((firstWeekdayOfMonth % 7) + 7) % 7
  const weekStart = ((firstDayOfWeek % 7) + 7) % 7
  const leadingEmpty = (firstWeekday - weekStart + 7) % 7

  const rows: CalendarWeekRow<T>[] = []
  const firstRowCount = Math.min(7 - leadingEmpty, dayCells.length)
  const firstRowDays = dayCells.slice(0, firstRowCount)
  rows.push({
    leadingEmpty,
    days: firstRowDays,
    trailingEmpty: 7 - leadingEmpty - firstRowDays.length,
  })

  for (let i = firstRowCount; i < dayCells.length; i += 7) {
    const days = dayCells.slice(i, i + 7)
    rows.push({
      leadingEmpty: 0,
      days,
      trailingEmpty: 7 - days.length,
    })
  }

  return rows
}
