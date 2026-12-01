// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import type { WeeklyReport } from '@/types/weeklyReport'
import { useGetLatestReportQuery } from '@/services/protectedRoutesAPI'
import { WeeklyReportCard } from './WeeklyReportCard'

const navigate = vi.fn()

vi.mock('@tanstack/react-router', () => ({ useNavigate: () => navigate }))
vi.mock('@/services/protectedRoutesAPI', () => ({
  useGetLatestReportQuery: vi.fn()
}))

const report = {
  id: 'report-1',
  week_start: '2026-11-20',
  week_end: '2026-11-26',
  created_at: '2026-11-27T12:00:05+00:00',
  source: 'ai',
  insights: {
    headline: 'Bench is climbing',
    wins: ['x'],
    focus_areas: ['y'],
    rest_note: '',
    next_week_tip: 'z'
  },
  metrics: {}
} as unknown as WeeklyReport

const respond = (value: WeeklyReport | null) =>
  vi.mocked(useGetLatestReportQuery).mockReturnValue({
    data: { report: value },
    isLoading: false
  } as unknown as ReturnType<typeof useGetLatestReportQuery>)

describe('WeeklyReportCard', () => {
  it('renders nothing when the report fails to load', () => {
    vi.mocked(useGetLatestReportQuery).mockReturnValue({
      data: undefined,
      isLoading: false,
      isError: true
    } as unknown as ReturnType<typeof useGetLatestReportQuery>)
    render(<WeeklyReportCard />)

    expect(screen.queryByText(/first weekly report/)).toBeNull()
    expect(screen.queryByRole('button', { name: 'Open report' })).toBeNull()
  })

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] })
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    navigate.mockClear()
  })

  it('announces a new report from Friday and opens it', () => {
    vi.setSystemTime(new Date(2026, 10, 28, 9))
    respond(report)
    render(<WeeklyReportCard />)

    expect(
      screen.getByRole('heading', { name: 'Your weekly report is ready' })
    ).toBeTruthy()
    expect(screen.getByText('Bench is climbing')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Open report' }))
    expect(navigate).toHaveBeenCalledWith({ to: '/weeklyReport' })
  })

  it("offers last week's report from Monday", () => {
    vi.setSystemTime(new Date(2026, 10, 30, 9))
    respond(report)
    render(<WeeklyReportCard />)

    expect(
      screen.getByRole('heading', { name: "Last week's report" })
    ).toBeTruthy()
    expect(screen.getByText('Nov 20 – Nov 26')).toBeTruthy()
  })

  it('says when the first report arrives before there is one', () => {
    vi.setSystemTime(new Date(2026, 10, 30, 9))
    respond(null)
    render(<WeeklyReportCard />)

    expect(
      screen.getByText('Your first weekly report arrives Friday')
    ).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Open report' })).toBeNull()
  })
})
