import { describe, expect, it } from 'vitest'
import { formatWeekRange, reportFreshness } from './reportDates'

// Week of Fri 20 Nov to Thu 26 Nov 2026
const WEEK_END = '2026-11-26'

describe('reportFreshness', () => {
  it('is new from the Friday it lands until Sunday night', () => {
    expect(reportFreshness(WEEK_END, new Date(2026, 10, 27, 0, 0))).toBe('new')
    expect(reportFreshness(WEEK_END, new Date(2026, 10, 29, 23, 59))).toBe('new')
  })

  it('is old from Monday until the next report lands', () => {
    expect(reportFreshness(WEEK_END, new Date(2026, 10, 30, 0, 0))).toBe('old')
    expect(reportFreshness(WEEK_END, new Date(2026, 11, 3, 23, 59))).toBe('old')
  })
})

describe('formatWeekRange', () => {
  it('shows both ends of the week', () => {
    expect(formatWeekRange('2026-11-20', WEEK_END)).toBe('Nov 20 – Nov 26')
  })
})
