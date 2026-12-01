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
    const limit = Math.min(Number(u.searchParams.get('limit') || 30), 100)
    const supa = userSupa(req)

    const { data, error } = await supa
      .from('edgar_signals')
      .select('*')
      .eq('dry_run', false)
      .gte('ts', EDGAR_LIVE_SINCE)
      .order('ts', { ascending: false })
      .limit(limit)

    if (error) {
      return NextResponse.json({ signals: [], error: error.message }, { status: 200 })
    }

    return NextResponse.json({ signals: data || [] })
  } catch (e) {
    return NextResponse.json({ signals: [], error: String(e) }, { status: 200 })
  }
}
