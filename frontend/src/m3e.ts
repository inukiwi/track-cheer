import '@fontsource-variable/roboto'
import 'material-symbols/outlined.css'

import '@m3e/web/theme'
import '@m3e/web/app-bar'
import '@m3e/web/avatar'
import '@m3e/web/bottom-sheet'
import '@m3e/web/button'
import '@m3e/web/callout'
import '@m3e/web/icon-button'
import '@m3e/web/icon'
import '@m3e/web/card'
import '@m3e/web/chips'
import '@m3e/web/content-pane'
import '@m3e/web/datepicker'
import '@m3e/web/dialog'
import '@m3e/web/divider'
import '@m3e/web/drawer-container'
import '@m3e/web/fab'
import '@m3e/web/form-field'
import '@m3e/web/list'
import '@m3e/web/heading'
import '@m3e/web/loading-indicator'
import '@m3e/web/menu'
import '@m3e/web/nav-menu'
import '@m3e/web/progress-indicator'
import '@m3e/web/seekbar'
import '@m3e/web/segmented-button'
import '@m3e/web/select'
import '@m3e/web/snackbar'
import '@m3e/web/stepper'
import '@m3e/web/switch'
import '@m3e/web/tabs'
import '@m3e/web/textarea-autosize'
import '@m3e/web/timepicker'
import '@m3e/web/tooltip'

import {
  buildLocalizedMonthWeeks,
  getLocaleFirstDayOfWeek,
  rotateWeekdays,
} from './utils/calendar'

interface LitTemplateResult {
  _$litType$: number
  strings: TemplateStringsArray
  values: unknown[]
}

interface MonthViewInstance extends HTMLElement {
  activeDate?: Date
}

const SPACER_STRINGS = ((strings: TemplateStringsArray, colspan: number) => {
  void colspan
  return strings
})`<td colspan="${0}"></td>`
const LIT_NOTHING = Symbol.for('lit-nothing')
const PATCHED_FLAG = Symbol('m3e-month-view-first-day-patched')

interface MonthViewPrototype {
  render?: (this: MonthViewInstance) => unknown
  [PATCHED_FLAG]?: boolean
}

function isLitTemplateResult(value: unknown): value is LitTemplateResult {
  if (typeof value !== 'object' || value === null) return false
  const candidate = value as Partial<LitTemplateResult>
  return (
    typeof candidate._$litType$ === 'number' &&
    Array.isArray(candidate.strings) &&
    Array.isArray(candidate.values)
  )
}

function patchCalendarFirstDayOfWeek(): void {
  if (typeof customElements === 'undefined') return
  const MonthViewCtor = customElements.get('m3e-month-view')
  if (!MonthViewCtor) return

  const proto = MonthViewCtor.prototype as MonthViewPrototype
  if (proto[PATCHED_FLAG] || typeof proto.render !== 'function') return

  const origRender = proto.render
  proto[PATCHED_FLAG] = true
  proto.render = function patchedMonthViewRender(this: MonthViewInstance): unknown {
    const result = origRender.call(this)
    const firstDayOfWeek = getLocaleFirstDayOfWeek()
    if (firstDayOfWeek === 0) return result

    if (!isLitTemplateResult(result) || result.values.length !== 2) return result

    const weekdayTemplates = result.values[0]
    const weekRowTemplates = result.values[1]
    if (!Array.isArray(weekdayTemplates) || weekdayTemplates.length !== 7) return result
    if (!Array.isArray(weekRowTemplates) || weekRowTemplates.length === 0) return result
    if (!(this.activeDate instanceof Date) || Number.isNaN(this.activeDate.getTime())) {
      return result
    }

    const dayCells: unknown[] = []
    let rowStrings: TemplateStringsArray | null = null
    for (const row of weekRowTemplates) {
      if (!isLitTemplateResult(row) || row.values.length !== 3 || !Array.isArray(row.values[1])) {
        return result
      }
      if (rowStrings === null) {
        rowStrings = row.strings
      }
      dayCells.push(...row.values[1])
    }
    if (rowStrings === null) return result

    const shiftedWeekdays = rotateWeekdays(weekdayTemplates, firstDayOfWeek)
    const firstWeekdayOfMonth = new Date(
      this.activeDate.getFullYear(),
      this.activeDate.getMonth(),
      1,
    ).getDay()
    const weeks = buildLocalizedMonthWeeks(dayCells, firstWeekdayOfMonth, firstDayOfWeek)

    const litType = result._$litType$
    const makeSpacer = (colspan: number): LitTemplateResult => ({
      _$litType$: litType,
      strings: SPACER_STRINGS,
      values: [colspan],
    })

    const newRows: LitTemplateResult[] = weeks.map((week) => ({
      _$litType$: litType,
      strings: rowStrings,
      values: [
        week.leadingEmpty > 0 ? makeSpacer(week.leadingEmpty) : LIT_NOTHING,
        week.days,
        week.trailingEmpty > 0 ? makeSpacer(week.trailingEmpty) : LIT_NOTHING,
      ],
    }))

    return {
      _$litType$: litType,
      strings: result.strings,
      values: [shiftedWeekdays, newRows],
    }
  }
}

patchCalendarFirstDayOfWeek()
