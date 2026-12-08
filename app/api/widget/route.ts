import { NextResponse } from 'next/server'
import { createClient } from '@supabase/supabase-js'

export const dynamic = 'force-dynamic'

const TARGET_RTK = Date.UTC(2027, 3, 30, 22, 0, 0)   // 1 May 2027, 00:00 in Berlin
const isDay = (s: any) => typeof s === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(s)

/** THE PLAN for the desktop widget. Read-only; the widget key travels in the Authorization header
 *  and is checked inside the database (lib/sql/widget.sql). No login, no other data. */
export async function GET(req: Request) {
  const token = (req.headers.get('authorization') || '').replace(/^Bearer /, '').trim()
  if (token.length < 32) return NextResponse.json({ error: 'key missing' }, { status: 401 })
  const q = new URL(req.url).searchParams.get('day')
  const day = isDay(q) ? q! : new Date().toISOString().slice(0, 10)
  const supa = createClient(process.env.NEXT_PUBLIC_SUPABASE_URL!, process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!, { auth: { persistSession: false, autoRefreshToken: false } })
  const { data, error } = await supa.rpc('widget_plan', { p_token: token, p_day: day })
  if (error) return NextResponse.json({ error: /function|schema cache/i.test(error.message) ? 'widget.sql not installed' : 'database error' }, { status: 500 })
  if (!data) return NextResponse.json({ error: 'key not valid' }, { status: 401 })
  return NextResponse.json({ ...data, countdown: Math.max(0, Math.ceil((TARGET_RTK - Date.now()) / 86400000)) }, { headers: { 'Cache-Control': 'no-store' } })
}
