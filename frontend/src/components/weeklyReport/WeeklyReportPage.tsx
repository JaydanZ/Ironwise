import { lazy, Suspense, useId, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import clsx from 'clsx'
import { useGetLatestReportQuery } from '@/services/protectedRoutesAPI'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue
} from '@/components/ui/select'
import { formatWeight } from '@/components/home/progress'
import {
  panelClass,
  panelHeaderClass,
  panelTitleClass,
  primaryButtonClass,
  skeletonClass
} from '@/components/profile/profileStyles'
import { MissedDay, ReportMetrics, WeeklyInsights, WeeklyReport } from '@/types/weeklyReport'
import { formatDay, formatWeekRange } from './reportDates'
import {
  changeLabel,
  defaultTrendExercise,
  NO_SESSIONS_HEADLINE,
  progressFor,
  STATUS_LABELS
} from './reportView'

const ExerciseTrendChart = lazy(() =>
  import('@/components/home/ExerciseTrendChart').then((module) => ({
    default: module.ExerciseTrendChart
  }))
)

const StatTile = ({ label, value, detail }: { label: string; value: string; detail?: string }) => (
  <div className={clsx(panelClass, 'px-4 py-4')}>
    <p className="text-xs font-medium uppercase tracking-wide text-neutral-400">{label}</p>
    <p className="mt-1 text-2xl font-semibold tabular-nums text-neutral-50">{value}</p>
    {detail && <p className="mt-0.5 text-sm text-neutral-400">{detail}</p>}
  </div>
)

const StatTiles = ({ metrics }: { metrics: ReportMetrics }) => {
  const { attendance, volume } = metrics
  const sessions = attendance.planned
    ? `${attendance.completed}/${attendance.planned}`
    : String(attendance.completed + attendance.extra_sessions)
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <StatTile
        label="Sessions"
        value={sessions}
        detail={attendance.planned ? 'planned sessions done' : 'sessions logged'}
      />
      {metrics.has_sessions && (
        <>
          <StatTile
            label="Volume"
            value={`${formatWeight(volume.this_week)} ${volume.unit}`}
            detail={`vs ${formatWeight(volume.baseline_average)} ${volume.unit} average`}
          />
          <StatTile label="New PRs" value={String(metrics.new_prs.length)} />
          <StatTile label="Streak" value={String(metrics.streak)} />
        </>
      )}
    </div>
  )
}

const ListPanel = ({ title, items }: { title: string; items: string[] }) => (
  <section className={panelClass}>
    <div className={panelHeaderClass}>
      <h2 className={panelTitleClass}>{title}</h2>
    </div>
    <ul className="space-y-2 px-4 py-4 text-sm leading-relaxed text-neutral-200 sm:px-6">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  </section>
)

const InsightsPanels = ({ insights }: { insights: WeeklyInsights }) => (
  <div className="grid gap-4 sm:grid-cols-2 sm:gap-6">
    <ListPanel title="What went well" items={insights.wins} />
    <ListPanel title="Focus next week" items={[...insights.focus_areas, insights.next_week_tip]} />
  </div>
)

const RestNote = ({ note }: { note: string }) => (
  <section
    aria-label="Recovery"
    className={clsx(panelClass, 'border-app-colors-300/60 px-4 py-4 sm:px-6')}
  >
    <p className="text-sm font-semibold text-app-colors-300">Time for a lighter week</p>
    <p className="mt-1 text-sm leading-relaxed text-neutral-200">{note}</p>
  </section>
)

const MissedDays = ({ days }: { days: MissedDay[] }) => (
  <ListPanel
    title="Missed sessions"
    items={days.map((day) =>
      [formatDay(day.date), [day.day, day.focus].filter(Boolean).join(' · ')].join(', ')
    )}
  />
)

const ExerciseProgressPanel = ({ metrics }: { metrics: ReportMetrics }) => {
  const selectId = useId()
  const [selected, setSelected] = useState<string | null>(null)
  const trends = metrics.exercise_trends
  const exercise = selected ?? defaultTrendExercise(metrics)
  const trend = trends.find((item) => item.exercise === exercise) ?? trends[0]
  if (!trend) return null

  const entry = progressFor(metrics.progress, trend.exercise)
  const change = entry ? changeLabel(entry) : null
  const only = trend.points.length === 1 ? trend.points[0] : null

  return (
    <section className={panelClass}>
      <div className={panelHeaderClass}>
        <label htmlFor={selectId} className={panelTitleClass}>
          Exercise progress
        </label>
        <Select value={trend.exercise} onValueChange={setSelected}>
          <SelectTrigger
            id={selectId}
            className="h-10 w-auto max-w-56 gap-2 border-neutral-700 bg-neutral-900 pl-3 pr-2.5 text-neutral-100 shadow-none"
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent align="end">
            {trends.map((item) => (
              <SelectItem key={item.exercise} value={item.exercise}>
                {item.exercise}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className="px-4 py-5 sm:px-6">
        <p className="mb-4 flex flex-wrap items-baseline gap-x-2 text-sm">
          <span
            className={clsx(
              'font-medium',
              entry?.status === 'improved' ? 'text-app-colors-300' : 'text-neutral-200'
            )}
          >
            {entry ? STATUS_LABELS[entry.status] : 'Not logged this week'}
          </span>
          {change && <span className="tabular-nums text-neutral-400">{change}</span>}
        </p>
        {only ? (
          <p className="text-sm text-neutral-300">
            Best set {formatWeight(only.set.weight)} {only.set.unit} × {only.set.reps}
          </p>
        ) : (
          <Suspense
            fallback={
              <div aria-busy="true" aria-label="Loading chart" className={clsx(skeletonClass, 'h-44 w-full')} />
            }
          >
            <ExerciseTrendChart trend={trend} periodLabel="weeks" />
          </Suspense>
        )}
      </div>
    </section>
  )
}

const ReportView = ({ report }: { report: WeeklyReport }) => {
  const { metrics, insights } = report
  const missed = metrics.attendance.missed_days
  const oftenSkipped = metrics.exercise_completion.often_skipped

  return (
    <div className="grid gap-4 sm:gap-6">
      <header>
        <p className="text-sm text-neutral-400">{formatWeekRange(report.week_start, report.week_end)}</p>
        <h1 className="mt-1 font-display text-3xl font-bold leading-tight text-neutral-50 sm:text-4xl">
          {insights?.headline ?? NO_SESSIONS_HEADLINE}
        </h1>
      </header>
      <StatTiles metrics={metrics} />
      {metrics.has_sessions ? (
        <>
          {insights && <InsightsPanels insights={insights} />}
          {insights?.rest_note && <RestNote note={insights.rest_note} />}
          {missed.length > 0 && <MissedDays days={missed} />}
          <ExerciseProgressPanel metrics={metrics} />
          {oftenSkipped.length > 0 && <ListPanel title="Often skipped" items={oftenSkipped} />}
        </>
      ) : (
        <>
          <section className={clsx(panelClass, 'px-4 py-5 sm:px-6')}>
            <p className="text-sm leading-relaxed text-neutral-300">
              You didn&rsquo;t log a session this week. Pick one planned day and start there; a short session still
              counts.
            </p>
          </section>
          {missed.length > 0 && <MissedDays days={missed} />}
        </>
      )}
    </div>
  )
}

export const WeeklyReportPage = () => {
  const navigate = useNavigate()
  const { data, isLoading, isError, isFetching, refetch } = useGetLatestReportQuery()
  const report = data?.report ?? null

  return (
    <main className="mx-auto w-full max-w-4xl px-4 pb-32 pt-8 sm:px-8 min-[800px]:pb-16 min-[800px]:pt-28">
      {isLoading ? (
        <div aria-busy="true" className="grid gap-4">
          <div className={clsx(skeletonClass, 'h-9 w-72')} />
          <div className={clsx(skeletonClass, 'h-24 w-full')} />
          <div className={clsx(skeletonClass, 'h-56 w-full')} />
        </div>
      ) : isError ? (
        <section role="alert" className={clsx(panelClass, 'px-4 py-8 sm:px-6')}>
          <p className="font-medium text-neutral-50">We couldn&rsquo;t load your weekly report</p>
          <p className="mt-1 text-sm text-neutral-400">Check your connection, then try again.</p>
          <Button
            variant="ghost"
            onClick={() => refetch()}
            disabled={isFetching}
            className="mt-4 h-10 border border-neutral-700 px-4 text-neutral-100"
          >
            {isFetching ? 'Retrying...' : 'Try again'}
          </Button>
        </section>
      ) : !report ? (
        <section className={clsx(panelClass, 'px-4 py-8 sm:px-6')}>
          <p className="font-medium text-neutral-50">No weekly report yet</p>
          <p className="mt-1 text-sm text-neutral-400">Your first report arrives on Friday.</p>
          <Button onClick={() => navigate({ to: '/home' })} className={clsx(primaryButtonClass, 'mt-4')}>
            Back to Home
          </Button>
        </section>
      ) : (
        <ReportView report={report} />
      )}
    </main>
  )
}
