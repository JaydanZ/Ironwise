import { localDateString } from '@/hooks/useWorkoutSession'
import { parseLogDate } from '@/components/training/workoutHistory'

export type ReportFreshness = 'new' | 'old'

// week_end is a Thursday; the report turns old on the Monday after
const DAYS_UNTIL_OLD = 4

export const reportFreshness = (
  weekEnd: string,
  today: Date
): ReportFreshness => {
  const turnsOld = parseLogDate(weekEnd)
  if (!turnsOld) return 'old'
  turnsOld.setDate(turnsOld.getDate() + DAYS_UNTIL_OLD)
  return localDateString(today) < localDateString(turnsOld) ? 'new' : 'old'
}

export const formatDay = (value: string): string =>
  parseLogDate(value)?.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric'
  }) ?? value

export const formatWeekRange = (weekStart: string, weekEnd: string): string =>
  `${formatDay(weekStart)} – ${formatDay(weekEnd)}`
