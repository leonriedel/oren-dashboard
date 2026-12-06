import { NextResponse } from 'next/server'
import { adminOnly } from '@/lib/apiAuth'
import { userSupa } from '@/lib/userSupa'
import { EDGAR_LIVE_SINCE } from '@/lib/edgarLive'

export const dynamic = 'force-dynamic'

// Edgar · realized profit per week and per month (closed live trades, USD) + what is still open.
// Realized trades are used on purpose: deposits and withdrawals would distort an equity-based figure.

type Bucket = { key: string; label: string; pnl: number; trades: number; wins: number }

const pad = (n: number) => String(n).padStart(2, '0')
const dayKey = (d: Date) => `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`
function weekStart(d: Date): Date {            // Monday of that week (UTC)
  const x = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()))
  x.setUTCDate(x.getUTCDate() - ((x.getUTCDay() + 6) % 7))
  return x
}
const MONTHS = ['Jan', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun', 'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez']

export async function GET(req: Request) {
  const denied = await adminOnly(req); if (denied) return denied
  try {
    const supa = userSupa(req)
    const [tr, eq, open] = await Promise.all([
      supa.from('edgar_trades').select('closed_at,pnl').eq('dry_run', false).gte('opened_at', EDGAR_LIVE_SINCE)
        .not('closed_at', 'is', null).order('closed_at', { ascending: true }).limit(2000),
      supa.from('edgar_equity').select('nav,unrealized,ts').eq('dry_run', false).gte('ts', EDGAR_LIVE_SINCE).order('ts', { ascending: false }).limit(1),
      supa.from('edgar_trades').select('id').eq('dry_run', false).gte('opened_at', EDGAR_LIVE_SINCE).is('closed_at', null),
    ])
    if (tr.error) return NextResponse.json({ available: false, error: tr.error.message })

    const weeks = new Map<string, Bucket>(), months = new Map<string, Bucket>()
    let total = 0, count = 0, wins = 0
    for (const t of tr.data || []) {
      const d = new Date(t.closed_at); const pnl = Number(t.pnl) || 0
      const ws = weekStart(d); const wk = dayKey(ws)
      const we = new Date(ws); we.setUTCDate(we.getUTCDate() + 4)
      const mk = `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}`
      const w = weeks.get(wk) || { key: wk, label: `${pad(ws.getUTCDate())}.${pad(ws.getUTCMonth() + 1)}. – ${pad(we.getUTCDate())}.${pad(we.getUTCMonth() + 1)}.`, pnl: 0, trades: 0, wins: 0 }
      const m = months.get(mk) || { key: mk, label: `${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`, pnl: 0, trades: 0, wins: 0 }
      for (const b of [w, m]) { b.pnl += pnl; b.trades += 1; if (pnl > 0) b.wins += 1 }
      weeks.set(wk, w); months.set(mk, m)
      total += pnl; count += 1; if (pnl > 0) wins += 1
    }
    const now = new Date()
    const thisWeek = weeks.get(dayKey(weekStart(now)))
    const thisMonth = months.get(`${now.getUTCFullYear()}-${pad(now.getUTCMonth() + 1)}`)
    const last = eq.data?.[0]
    return NextResponse.json({
      available: true,
      week: { pnl: thisWeek?.pnl || 0, trades: thisWeek?.trades || 0 },
      month: { pnl: thisMonth?.pnl || 0, trades: thisMonth?.trades || 0 },
      total: { pnl: total, trades: count, wins },
      open: { unrealized: Number(last?.unrealized) || 0, positions: (open.data || []).length, asOf: last?.ts || null },
      nav: Number(last?.nav) || 0,
      weeks: Array.from(weeks.values()).reverse().slice(0, 12),
      months: Array.from(months.values()).reverse().slice(0, 12),
    })
  } catch (e) {
    return NextResponse.json({ available: false, error: String(e) })
  }
}
