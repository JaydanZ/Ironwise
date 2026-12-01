import { useId } from 'react'
import { useNavigate } from '@tanstack/react-router'
import clsx from 'clsx'
import { useGetLatestReportQuery } from '@/services/protectedRoutesAPI'
import { Button } from '@/components/ui/button'
import {
  panelClass,
  primaryButtonClass,
  skeletonClass
} from '@/components/profile/profileStyles'
import {
  formatWeekRange,
  reportFreshness
} from '@/components/weeklyReport/reportDates'
import { NO_SESSIONS_HEADLINE } from '@/components/weeklyReport/reportView'

export const WeeklyReportCard = () => {
  const titleId = useId()
  const navigate = useNavigate()
  const { data, isLoading, isError } = useGetLatestReportQuery()

  if (isLoading) {
    return (
      <section
        aria-busy="true"
        className={clsx(panelClass, 'px-4 py-5 sm:px-6')}
      >
        <div className={clsx(skeletonClass, 'h-5 w-48')} />
        <div className={clsx(skeletonClass, 'mt-2 h-4 w-64')} />
      </section>
    )
  }

  if (isError) return null

  const report = data?.report ?? null
  if (!report) {
    return (
      <section className={clsx(panelClass, 'px-4 py-5 sm:px-6')}>
        <p className="font-medium text-neutral-50">
          Your first weekly report arrives Friday
        </p>
        <p className="mt-1 text-sm text-neutral-400">
          Log your sessions this week and we&rsquo;ll review them for you.
        </p>
      </section>
    )
  }

  const isNew = reportFreshness(report.week_end, new Date()) === 'new'

  return (
    <section
      aria-labelledby={titleId}
      className={clsx(
        panelClass,
        'flex flex-col gap-4 px-4 py-5 sm:flex-row sm:items-center sm:justify-between sm:px-6',
        isNew && 'border-app-colors-300/60'
      )}
    >
      <div className="min-w-0">
        <p
          className={clsx(
            'text-xs font-semibold uppercase tracking-wide',
            isNew ? 'text-app-colors-300' : 'text-neutral-500'
          )}
        >
          {isNew ? 'New' : formatWeekRange(report.week_start, report.week_end)}
        </p>
        <h2 id={titleId} className="mt-1 font-semibold text-neutral-50">
          {isNew ? 'Your weekly report is ready' : "Last week's report"}
        </h2>
        <p className="mt-1 truncate text-sm text-neutral-400">
          {report.insights?.headline ?? NO_SESSIONS_HEADLINE}
        </p>
      </div>
      <Button
        onClick={() => navigate({ to: '/weeklyReport' })}
        variant={isNew ? 'default' : 'ghost'}
        className={clsx(
          'shrink-0',
          isNew
            ? primaryButtonClass
            : 'h-10 border border-neutral-700 px-4 text-neutral-100 hover:bg-neutral-800/70'
        )}
      >
        Open report
      </Button>
    </section>
  )
}
