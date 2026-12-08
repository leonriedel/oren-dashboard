import { NextResponse } from 'next/server'
import { createClient } from '@supabase/supabase-js'

export const runtime = 'nodejs'
export const dynamic = 'force-dynamic'
export const maxDuration = 30

const TARGET_RTK = Date.UTC(2027, 3, 30, 22, 0, 0)   // 1 May 2027, 00:00 in Berlin
const isDay = (s: any) => typeof s === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(s)
const addDays = (day: string, n: number) => { const d = new Date(day + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10) }
const NO_STORE = { headers: { 'Cache-Control': 'no-store' } }

/** Data for the desktop widgets (view = plan | bots | mail | calendar). Read-only. The widget key travels in the
 *  Authorization header and is checked inside the database (lib/sql/widget.sql, widget2.sql).
 *  Deliberately no balances or profit figures: a widget sits on an open screen. */
export async function GET(req: Request) {
  const token = (req.headers.get('authorization') || '').replace(/^Bearer /, '').trim()
  if (token.length < 32) return NextResponse.json({ error: 'key missing' }, { status: 401 })
  const u = new URL(req.url)
  const view = u.searchParams.get('view') || 'plan'
  const day = isDay(u.searchParams.get('day')) ? u.searchParams.get('day')! : new Date().toISOString().slice(0, 10)
  const tz = u.searchParams.get('tz') || 'Europe/Berlin'
  const supa = createClient(process.env.NEXT_PUBLIC_SUPABASE_URL!, process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!, {
    auth: { persistSession: false, autoRefreshToken: false },
    global: { fetch: (input: any, init?: any) => fetch(input, { ...init, cache: 'no-store' }) },   // never serve a remembered answer: Next.js would otherwise freeze the first database reply
  })
  const dbError = (m: string) => NextResponse.json({ error: /function|schema cache/i.test(m) ? 'widget sql not installed' : 'database error' }, { status: 500 })
  const badKey = () => NextResponse.json({ error: 'key not valid' }, { status: 401 })

  if (view === 'plan') {
    const { data, error } = await supa.rpc('widget_plan', { p_token: token, p_day: day })
    if (error) return dbError(error.message)
    if (!data) return badKey()
    return NextResponse.json({ ...data, countdown: Math.max(0, Math.ceil((TARGET_RTK - Date.now()) / 86400000)) }, NO_STORE)
  }

  if (view === 'bots') {
    const { data, error } = await supa.rpc('widget_bots', { p_token: token })
    if (error) return dbError(error.message)
    if (!data) return badKey()
    const age = (ts: any) => ts ? Math.max(0, Math.round((Date.now() - new Date(ts).getTime()) / 60000)) : -1
    const e: any = data.edgar, w: any = data.waldemar
    const eAge = age(e?.heartbeat), wAge = age(w?.ts)
    const pairs = Object.entries((w?.pairs || {}) as Record<string, any>)
    return NextResponse.json({
      edgar: { state: !e ? 'unknown' : eAge >= 0 && eAge < 40 ? 'ok' : 'offline', live: e?.mode === 'ibkr-swing' || e?.mode === 'live', positions: Number(data.edgar_open) || 0, ageMin: eAge },
      waldemar: { state: !w ? 'unknown' : wAge >= 0 && wAge < 45 ? 'ok' : 'offline', live: !!w?.live, holding: pairs.filter(([, p]) => (Number(p?.value) || 0) >= 10).map(([k]) => k.split('/')[0]), ageMin: wAge },
    }, NO_STORE)
  }

  if (view === 'mail' || view === 'calendar') {
    const { data: ok, error } = await supa.rpc('widget_check', { p_token: token })
    if (error) return dbError(error.message)
    if (!ok) return badKey()

    if (view === 'mail') {
      const mail = await fetch(`${u.origin}/api/mail`, { cache: 'no-store', headers: { 'x-widget-key': token } }).then(r => r.json()).catch(() => null)
      const configured = !!mail && !mail.error
      return NextResponse.json({
        configured, unread: mail?.unread || 0,
        items: ((mail?.mails || []) as any[]).slice(0, 6).map((m, i) => ({ id: String(m.uid ?? i), from: String(m.from || ''), subject: String(m.subject || ''), unread: !!m.unread })),
      }, NO_STORE)
    }

    const cal = await fetch(`${u.origin}/api/calendar`, { cache: 'no-store' }).then(r => r.json()).catch(() => null)
    const local = (ts: string, o: Intl.DateTimeFormatOptions, loc = 'de-DE') => { try { return new Date(ts).toLocaleString(loc, { timeZone: tz, ...o }) } catch { return '' } }
    const tomorrow = addDays(day, 1), until = addDays(day, 7)
    const events = ((cal?.events || []) as any[])
      .filter(e => e?.date)
      .map((e, i) => {
        const d = local(e.date, { year: 'numeric', month: '2-digit', day: '2-digit' }, 'en-CA').slice(0, 10)
        const time = local(e.date, { hour: '2-digit', minute: '2-digit', hour12: false })
        return { id: String(e.id ?? i), title: String(e.title || ''), day: d, time: time === '00:00' ? '' : time,
          label: d === day ? 'Heute' : d === tomorrow ? 'Morgen' : local(e.date, { weekday: 'short', day: '2-digit', month: '2-digit' }) }
      })
      .filter(e => e.day >= day && e.day <= until)
      .sort((a, b) => (a.day + (a.time || '00:00')).localeCompare(b.day + (b.time || '00:00')))
      .slice(0, 8)
    return NextResponse.json({ configured: !!cal && !cal.error, events }, NO_STORE)
  }

  return NextResponse.json({ error: 'unknown view' }, { status: 400 })
}
