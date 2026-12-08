import { NextResponse } from 'next/server'
import { adminOnly } from '@/lib/apiAuth'
import { userSupa } from '@/lib/userSupa'
import { waldemarSummary } from '@/lib/waldemar'
import { DEADLINE_COLS, addDays, daysBetween, eur, fmtDay, syncDeadlinesToPlan, type Deadline } from '@/lib/plan'

// OREN · morning briefing: everything that matters today in one answer (plan, deadlines, calendar, mail, bots).
export const runtime = 'nodejs'
export const dynamic = 'force-dynamic'
export const maxDuration = 30

const RTK_TARGET = Date.UTC(2027, 3, 30, 22, 0, 0)     // 1 May 2027, 00:00 Berlin

export async function GET(req: Request) {
  const denied = await adminOnly(req); if (denied) return denied
  const u = new URL(req.url)
  const today = /^\d{4}-\d{2}-\d{2}$/.test(u.searchParams.get('date') || '') ? u.searchParams.get('date')! : new Date().toISOString().slice(0, 10)
  const tz = u.searchParams.get('tz') || 'Europe/Berlin'
  const auth = { authorization: req.headers.get('authorization') || '' }
  const supa = userSupa(req)
  const { data: who } = await supa.auth.getUser((auth.authorization || '').replace(/^Bearer /, ''))
  const uid = who?.user?.id || ''
  const get = (path: string) => fetch(`${u.origin}${path}`, { cache: 'no-store', headers: auth }).then(r => r.json()).catch(() => null)

  if (uid) await syncDeadlinesToPlan(supa, uid, today).catch(() => 0)

  const [tasksR, overdueR, dlR, cal, mail, eStatus, ePeriods, ePos, eSig, wal] = await Promise.all([
    supa.from('plan_tasks').select('id,text,done,top,position').eq('day', today).order('top', { ascending: false }).order('position'),
    supa.from('plan_tasks').select('id,text,day').lt('day', today).eq('done', false).order('day'),
    supa.from('deadlines').select(DEADLINE_COLS).eq('done', false).lte('due', addDays(today, 14)).order('due'),
    get('/api/calendar'), get('/api/mail'),
    get('/api/edgar/scalper/status'), get('/api/edgar/scalper/periods'), get('/api/edgar/scalper/positions'), get('/api/edgar/scalper/signals?limit=10'),
    waldemarSummary(supa).catch(() => null),
  ])

  const tasks = tasksR.data || []
  const open = tasks.filter(t => !t.done)
  const deadlines = ((dlR.data || []) as Deadline[]).map(d => ({ id: d.id, title: d.title, due: d.due, amount: d.amount, daysLeft: daysBetween(today, d.due) }))

  const localDay = (isoTs: string) => { try { return new Date(isoTs).toLocaleDateString('en-CA', { timeZone: tz }) } catch { return String(isoTs).slice(0, 10) } }
  const localTime = (isoTs: string) => { try { return new Date(isoTs).toLocaleTimeString('de-DE', { timeZone: tz, hour: '2-digit', minute: '2-digit' }) } catch { return '' } }
  const tomorrow = addDays(today, 1)
  const events = ((cal?.events || []) as any[])
    .map(e => ({ title: e.title, day: e.date ? localDay(e.date) : '', time: e.date && !/T00:00:00/.test(new Date(e.date).toISOString()) ? localTime(e.date) : '', location: e.location || null }))
    .filter(e => e.day === today || e.day === tomorrow)
    .sort((a, b) => (a.day + a.time).localeCompare(b.day + b.time))

  const mails = { configured: !mail?.error, unread: mail?.unread || 0, items: ((mail?.mails || []) as any[]).filter(m => m.unread).slice(0, 5).map(m => ({ from: m.from, subject: m.subject })) }

  const since = Date.now() - 36 * 3600 * 1000
  const edgar = eStatus && !eStatus.error ? {
    available: true, alive: !!eStatus.alive, mode: eStatus.mode, lastError: eStatus.alive ? null : eStatus.lastError || null,
    nav: ePeriods?.nav || 0, unrealized: ePeriods?.open?.unrealized || 0,
    positions: ((ePos?.positions || []) as any[]).map(p => p.symbol),
    newSignals: ((eSig?.signals || []) as any[]).filter(s => new Date(s.ts).getTime() > since).map(s => ({ symbol: s.symbol, kind: (s.reasons || [])[0] || '', acted: !!s.acted })),
    week: ePeriods?.week?.pnl || 0, month: ePeriods?.month?.pnl || 0, total: ePeriods?.total?.pnl || 0,
  } : { available: false }

  const w: any = wal
  const waldemar = w?.available ? {
    available: true, stale: !!w.stale, live: !!w.status.live, equity: Number(w.status.equity) || 0, today: w.todayPnl || 0, month: w.monthPnl || 0,
    coins: Object.entries(w.status.pairs || {}).map(([pair, p]: [string, any]) => ({ pair, up: !!p.up, holding: (Number(p.value) || 0) >= 10, gap: p.ma ? Number(p.close) / Number(p.ma) - 1 : null })),
  } : { available: false }

  const countdownDays = Math.max(0, Math.floor((RTK_TARGET - Date.now()) / 86400000))

  // ─── the spoken version (plain German, du) ───
  const s: string[] = []
  const tops = open.filter(t => t.top)
  s.push(open.length === 0
    ? (tasks.length ? 'Für heute ist schon alles abgehakt.' : 'Für heute steht noch nichts im Plan.')
    : `Heute stehen ${open.length} ${open.length === 1 ? 'Aufgabe' : 'Aufgaben'} an.${tops.length ? ` Deine Top ${tops.length}: ${tops.map(t => t.text.split(' · ')[0]).join('; ')}.` : ' Du hast noch keine Top 3 festgelegt.'}`)
  if ((overdueR.data || []).length) s.push(`${overdueR.data!.length} ${overdueR.data!.length === 1 ? 'Aufgabe ist' : 'Aufgaben sind'} von früher offen.`)
  const late = deadlines.filter(d => d.daysLeft < 0), soon = deadlines.filter(d => d.daysLeft >= 0 && d.daysLeft <= 7)
  if (late.length) s.push(`Überfällig: ${late.map(d => d.title).join(', ')}.`)
  if (soon.length) s.push(`Fristen diese Woche: ${soon.map(d => `${d.title} ${d.daysLeft === 0 ? 'heute' : d.daysLeft === 1 ? 'morgen' : `am ${fmtDay(d.due)}`}${d.amount != null ? `, ${eur(Number(d.amount))}` : ''}`).join('; ')}.`)
  const todayEv = events.filter(e => e.day === today)
  if (todayEv.length) s.push(`Termine heute: ${todayEv.map(e => `${e.time ? e.time + ' ' : ''}${e.title}`).join(', ')}.`)
  if (mails.unread) s.push(`${mails.unread} ungelesene ${mails.unread === 1 ? 'Mail' : 'Mails'}.`)
  if (edgar.available) {
    const e: any = edgar
    s.push(!e.alive ? 'Achtung: Edgar meldet sich nicht. Schau nach der Gateway.' :
      `Edgar läuft und hält ${e.positions.length ? e.positions.join(', ') : 'gerade nichts'}.${e.newSignals.length ? ` Neue Signale: ${e.newSignals.map((x: any) => x.symbol).join(', ')}.` : ''}${e.month ? ` Diesen Monat ${e.month >= 0 ? 'plus' : 'minus'} ${Math.abs(Math.round(e.month))} Dollar.` : ''}`)
  }
  if (waldemar.available) {
    const x: any = waldemar
    const held = x.coins.filter((c: any) => c.holding).map((c: any) => c.pair.split('/')[0])
    s.push(x.stale ? 'Waldemar hat sich länger nicht gemeldet.' : held.length ? `Waldemar hält ${held.join(' und ')}.` : 'Waldemar wartet in Euro auf die Trendwende.')
  }
  s.push(`Noch ${countdownDays} Tage bis zum ersten Mai.`)

  return NextResponse.json({
    date: today, generatedAt: new Date().toISOString(), countdownDays,
    plan: { open, doneCount: tasks.length - open.length, total: tasks.length, overdue: overdueR.data || [], needsSql: !!tasksR.error },
    deadlines, deadlinesNeedSql: !!dlR.error, events, mails, edgar, waldemar,
    speech: s.join(' '),
  })
}
