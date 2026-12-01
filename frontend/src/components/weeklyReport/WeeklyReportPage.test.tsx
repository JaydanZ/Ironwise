// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import type { ExerciseTrend } from '@/components/home/progress'
import type { WeeklyReport } from '@/types/weeklyReport'
import { useGetLatestReportQuery } from '@/services/protectedRoutesAPI'
import { WeeklyReportPage } from './WeeklyReportPage'

vi.mock('@/services/protectedRoutesAPI', () => ({
  useGetLatestReportQuery: vi.fn()
}))
vi.mock('@tanstack/react-router', () => ({ useNavigate: () => vi.fn() }))
vi.mock('@/components/home/ExerciseTrendChart', () => ({
  ExerciseTrendChart: ({ trend }: { trend: ExerciseTrend }) => (
    <div data-testid="trend-chart">{trend.exercise}</div>
  )
}))
// Radix Select needs pointer APIs happy-dom lacks; a native select exercises the same wiring
vi.mock('@/components/ui/select', () => ({
  Select: ({
    value,
    onValueChange,
    children
  }: {
    value: string
    onValueChange: (value: string) => void
    children: ReactNode
  }) => (
    <select
      aria-label="Exercise"
      value={value}
      onChange={(event) => onValueChange(event.target.value)}
    >
      {children}
    </select>
  ),
  SelectTrigger: () => null,
  SelectValue: () => null,
  SelectContent: ({ children }: { children: ReactNode }) => <>{children}</>,
  SelectItem: ({ value, children }: { value: string; children: ReactNode }) => (
    <option value={value}>{children}</option>
  )
}))

const WEEKS = ['2026-10-23', '2026-10-30', '2026-11-06', '2026-11-13', '2026-11-20']

const trend = (exercise: string, values: number[]): ExerciseTrend => ({
  exercise,
  unit: 'kg',
  points: values.map((value, index) => ({
    date: WEEKS[WEEKS.length - values.length + index],
    value,
    set: { weight: value, unit: 'kg', reps: 1, e1rm: value }
  }))
})

const aiReport: WeeklyReport = {
  id: 'report-1',
  week_start: '2026-11-20',
  week_end: '2026-11-26',
  created_at: '2026-11-27T12:00:05+00:00',
  source: 'ai',
  insights: {
    headline: 'Bench is climbing',
    wins: ['Bench Press up 5 kg'],
    focus_areas: ['Hit Wednesday legs'],
    rest_note: '',
    next_week_tip: 'Add 2.5 kg to bench'
  },
  metrics: {
    week_start: '2026-11-20',
    week_end: '2026-11-26',
    has_sessions: true,
    attendance: {
      planned: 3,
      completed: 2,
      extra_sessions: 0,
      missed_days: [{ date: '2026-11-25', day: 'Wednesday', focus: 'Legs' }],
      baseline: []
    },
    exercise_completion: { skipped: [], short_sets: [], often_skipped: [] },
    progress: [
      { exercise: 'Back Squat', measure: 'e1rm', unit: 'kg', status: 'held', best: 140, baseline_best: 140, change: 0, volume: 1400, baseline_volume: 1300 },
      { exercise: 'Bench Press', measure: 'e1rm', unit: 'kg', status: 'improved', best: 105, baseline_best: 100, change: 5, volume: 900, baseline_volume: 800 },
      { exercise: 'Deadlift', measure: 'e1rm', unit: 'kg', status: 'new', best: 180, baseline_best: null, change: null, volume: 900, baseline_volume: 0 }
    ],
    volume: { unit: 'kg', this_week: 3200, baseline_average: 2100 },
    new_prs: [],
    streak: 6,
    exercise_trends: [
      trend('Back Squat', [130, 135, 140, 140, 140]),
      trend('Bench Press', [95, 98, 100, 100, 105]),
      trend('Deadlift', [180])
    ],
    rest: { suggested: false, reasons: [] }
  }
}

const templateReport: WeeklyReport = {
  ...aiReport,
  source: 'template',
  insights: null,
  metrics: {
    ...aiReport.metrics,
    has_sessions: false,
    attendance: {
      ...aiReport.metrics.attendance,
      completed: 0,
      missed_days: [
        { date: '2026-11-20', day: 'Friday', focus: 'Pull' },
        { date: '2026-11-23', day: 'Monday', focus: 'Push' }
      ]
    },
    progress: [],
    exercise_trends: []
  }
}

const showReport = (report: WeeklyReport) =>
  vi.mocked(useGetLatestReportQuery).mockReturnValue({
    data: { report },
    isLoading: false,
    isError: false,
    isFetching: false,
    refetch: vi.fn()
  } as unknown as ReturnType<typeof useGetLatestReportQuery>)

describe('WeeklyReportPage', () => {
  afterEach(cleanup)

  it('shows the stat tiles, insights and the chart for the biggest mover, and switches exercise', async () => {
    showReport(aiReport)
    render(<WeeklyReportPage />)

    expect(screen.getByRole('heading', { level: 1, name: 'Bench is climbing' })).toBeTruthy()
    expect(screen.getByText('2/3')).toBeTruthy()
    expect(screen.getByText('Bench Press up 5 kg')).toBeTruthy()
    expect((await screen.findByTestId('trend-chart')).textContent).toBe('Bench Press')
    expect(screen.getByText(/\+5 kg est\. 1RM/)).toBeTruthy()

    fireEvent.change(screen.getByLabelText('Exercise'), { target: { value: 'Back Squat' } })

    expect((await screen.findByTestId('trend-chart')).textContent).toBe('Back Squat')
  })

  it('shows the badge and best set instead of a chart for a single-week exercise', async () => {
    showReport(aiReport)
    render(<WeeklyReportPage />)

    fireEvent.change(await screen.findByLabelText('Exercise'), { target: { value: 'Deadlift' } })

    expect(screen.queryByTestId('trend-chart')).toBeNull()
    expect(screen.getByText('New this week')).toBeTruthy()
    expect(screen.getByText(/Best set 180 kg × 1/)).toBeTruthy()
  })

  it('shows missed days and no chart for a week with nothing logged', () => {
    showReport(templateReport)
    render(<WeeklyReportPage />)

    expect(screen.getByRole('heading', { level: 1, name: 'No sessions logged this week' })).toBeTruthy()
    expect(screen.getByText(/Friday · Pull/)).toBeTruthy()
    expect(screen.getByText(/Monday · Push/)).toBeTruthy()
    expect(screen.queryByLabelText('Exercise')).toBeNull()
  })
})
