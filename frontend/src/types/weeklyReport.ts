import type { BestSet, ExerciseTrend } from '@/components/home/progress'
import type { WeightUnit } from './workoutSession'

export type ReportSource = 'ai' | 'template' | 'fallback'
export type ProgressStatus = 'improved' | 'held' | 'dropped' | 'new'
export type RestReason = 'sustained_load' | 'strength_drop' | 'plateau'

export interface WeekAttendance {
  week_start: string
  planned: number
  completed: number
  extra_sessions: number
}

export interface MissedDay {
  date: string
  day: string | null
  focus: string | null
}

export interface ExerciseProgress {
  exercise: string
  measure: 'e1rm' | 'reps'
  unit: WeightUnit | null
  status: ProgressStatus
  best: number
  baseline_best: number | null
  change: number | null
  volume: number | null
  baseline_volume: number | null
}

export interface NewRecord {
  exercise: string
  set: BestSet
  e1rm: number
  previous: number
  unit: WeightUnit
}

export interface ReportMetrics {
  week_start: string
  week_end: string
  has_sessions: boolean
  attendance: {
    planned: number
    completed: number
    extra_sessions: number
    missed_days: MissedDay[]
    baseline: WeekAttendance[]
  }
  exercise_completion: {
    skipped: { date: string; exercise: string }[]
    short_sets: { date: string; exercise: string; planned: number; logged: number }[]
    often_skipped: string[]
  }
  progress: ExerciseProgress[]
  volume: { unit: WeightUnit; this_week: number; baseline_average: number }
  new_prs: NewRecord[]
  streak: number
  exercise_trends: ExerciseTrend[]
  rest: { suggested: boolean; reasons: RestReason[] }
}

export interface WeeklyInsights {
  headline: string
  wins: string[]
  focus_areas: string[]
  rest_note: string
  next_week_tip: string
}

export interface WeeklyReport {
  id: string
  week_start: string
  week_end: string
  created_at: string
  source: ReportSource
  metrics: ReportMetrics
  insights: WeeklyInsights | null
}

export interface LatestReportResponse {
  report: WeeklyReport | null
}
