import { NextResponse } from 'next/server'
import { createClient } from '@supabase/supabase-js'
import { adminOnly } from '@/lib/apiAuth'
import { userSupa } from '@/lib/userSupa'
import { EDGAR_LIVE_SINCE } from '@/lib/edgarLive'

const SUPA_URL = process.env.NEXT_PUBLIC_SUPABASE_URL!
const KEY = process.env.SUPABASE_SERVICE_ROLE_KEY || process.env.SUPABASE_SECRET_KEY!

export async function GET(req: Request) {
  const denied = await adminOnly(req); if (denied) return denied
  try {
    const u = new URL(req.url)
    const days = Math.min(Number(u.searchParams.get('days') || 7), 90)
    const supa = userSupa(req)
    const since = new Date(Date.now() - days * 24 * 60 * 60 * 1000).toISOString()

    const { data, error } = await supa
      .from('edgar_equity')
      .select('*')
      .eq('dry_run', false)
      .gte('ts', since > EDGAR_LIVE_SINCE ? since : EDGAR_LIVE_SINCE)
      .gte('ts', since)
      .order('ts', { ascending: true })

    if (error) {
      return NextResponse.json({ equity: [], error: error.message }, { status: 200 })
    }

    return NextResponse.json({ equity: data || [] })
  } catch (e) {
    return NextResponse.json({ equity: [], error: String(e) }, { status: 200 })
  }
}
