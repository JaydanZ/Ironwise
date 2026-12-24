import { createFileRoute, redirect } from '@tanstack/react-router'
import { WeeklyReportPage } from '@/components/weeklyReport/WeeklyReportPage'

export const Route = createFileRoute('/weeklyReport')({
  component: WeeklyReportPage,
  beforeLoad: async () => {
    const tokenInStore = await cookieStore.get('auth_token')
    if (!tokenInStore?.value) {
      throw redirect({ to: '/' })
    }
  }
})
