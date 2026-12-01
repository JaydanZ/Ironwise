import { formatWeight } from '@/components/home/progress'
import { ExerciseProgress, ProgressStatus, ReportMetrics } from '@/types/weeklyReport'

export const NO_SESSIONS_HEADLINE = 'No sessions logged this week'

export const STATUS_LABELS: Record<ProgressStatus, string> = {
  improved: 'Improved',
  held: 'Held steady',
  dropped: 'Dropped',
  new: 'New this week'
}

const sameExercise = (a: string, b: string) =>
  a.trim().toLowerCase() === b.trim().toLowerCase()

export const progressFor = (
  progress: ExerciseProgress[],
  exercise: string
): ExerciseProgress | undefined =>
  progress.find((entry) => sameExercise(entry.exercise, exercise))

export const changeLabel = (entry: ExerciseProgress): string | null => {
  if (entry.change === null) return null
  const sign = entry.change > 0 ? '+' : entry.change < 0 ? '−' : '±'
  const amount = formatWeight(Math.abs(entry.change))
  return entry.measure === 'e1rm'
    ? `${sign}${amount} ${entry.unit} est. 1RM`
    : `${sign}${amount} reps`
}

export const defaultTrendExercise = (metrics: ReportMetrics): string | null => {
  const charted = metrics.progress.filter(
    (entry) =>
      entry.change !== null &&
      metrics.exercise_trends.some((trend) => sameExercise(trend.exercise, entry.exercise))
  )
  const biggest = charted.reduce<ExerciseProgress | null>(
    (best, entry) =>
      !best || Math.abs(entry.change ?? 0) > Math.abs(best.change ?? 0) ? entry : best,
    null
  )
  const match = biggest
    ? metrics.exercise_trends.find((trend) => sameExercise(trend.exercise, biggest.exercise))
    : undefined
  return match?.exercise ?? metrics.exercise_trends[0]?.exercise ?? null
}
