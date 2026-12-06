import { NextResponse } from 'next/server'
import {
  db, requireAdmin, loadHistory, computeFactors, getFundamentals, companyNews, nextEarnings, regime, pool, ANTHROPIC_KEY,
  lensCandidates, lensScore, tradePlan, analystTrend, THEMES, type LensKey,
} from '@/lib/radar/engine'

// RADAR · daily scan. GET → today's scan (computes once per trading day). POST → force recompute.
export const runtime = 'nodejs'
export const dynamic = 'force-dynamic'
export const maxDuration = 60

export async function GET(req: Request) { return run(req, false) }
export async function POST(req: Request) { return run(req, true) }

async function run(req: Request, force: boolean) {
  if (!(await requireAdmin(req))) return NextResponse.json({ error: 'forbidden' }, { status: 403 })
  const supa = db()
  const h = await loadHistory(supa)
  if (h.days.length < 55) return NextResponse.json({ notReady: true, tradingDays: h.days.length })
  const day = h.days[h.days.length - 1]

  if (!force) {
    const { data } = await supa.from('radar_scans').select('result').eq('day', day).maybeSingle()
    if (data?.result) return NextResponse.json(data.result)
  }

  const factors = computeFactors(h)
  const reg = regime(h, factors)

  // ─── four lenses on the same market ───
  const LENSES: { key: LensKey; pre: number; keep: number }[] = [
    { key: 'momentum', pre: 60, keep: 20 }, { key: 'tech', pre: 22, keep: 15 }, { key: 'risk', pre: 30, keep: 15 }, { key: 'dip', pre: 25, keep: 15 },
  ]
  const cands = LENSES.map(l => ({ ...l, rows: lensCandidates(factors, l.key, l.pre) }))
  const allSyms = Array.from(new Set(cands.flatMap(c => c.rows.map(r => r.f.symbol))))
  const growthFor = new Set(cands.flatMap(c => c.rows.slice(0, c.key === 'momentum' ? 35 : 10).map(r => r.f.symbol)))
  const fund = await getFundamentals(supa, allSyms, growthFor)

  const ranked = cands.map(c => ({
    key: c.key,
    rows: c.rows
      .map(r => {
        const row = fund.get(r.f.symbol); const p = row?.profile || null
        return { f: r.f, p, growth: row?.growth ?? null, score: lensScore(c.key, r.base, r.f, p?.mktCap ?? null, row?.growth ?? null) }
      })
      .filter(x => !x.p || (!x.p.isEtf && !x.p.isFund))
      .filter(x => c.key !== 'momentum' || !x.p?.mktCap || x.p.mktCap <= 20e9)
      .sort((a, b) => b.score - a.score)
      .slice(0, c.keep),
  }))

  // news + earnings for the top 5 of every lens, analyst ratings for the top 3, then one AI pass for the briefs
  const topSyms = Array.from(new Set(ranked.flatMap(l => l.rows.slice(0, 5).map(x => x.f.symbol))))
  const ratedSyms = new Set(ranked.flatMap(l => l.rows.slice(0, 3).map(x => x.f.symbol)))
  const bySym = new Map(ranked.flatMap(l => l.rows.map(x => [x.f.symbol, { ...x, lens: l.key }] as const)))
  const extra = new Map<string, { news: any[]; earnings: string | null; analysts: any }>()
  await pool(topSyms.map(s => async () => {
    extra.set(s, { news: await companyNews(s), earnings: await nextEarnings(s), analysts: ratedSyms.has(s) ? await analystTrend(s) : null })
  }), 4)

  let briefs: Record<string, any> = {}
  if (ANTHROPIC_KEY && topSyms.length) {
    const payload = topSyms.map(s => {
      const x = bySym.get(s)!
      return {
        symbol: s, name: x.p?.name, sector: x.p?.sector, industry: x.p?.industry, theme: THEMES[s] || null, mktCapB: x.p?.mktCap ? +(x.p.mktCap / 1e9).toFixed(2) : null,
        about: x.p?.description?.slice(0, 260), revenueGrowthYoY: x.growth != null ? +(x.growth * 100).toFixed(0) + '%' : null,
        ret1m: pct(x.f.r21), ret3m: pct(x.f.r63), ret6m: x.f.r126 != null ? pct(x.f.r126) : null, rsPercentile: x.f.rs,
        fromHigh60: pct(x.f.distHigh), volumeVs50d: +x.f.volRatio.toFixed(2), extended: x.f.extended, nextEarnings: extra.get(s)?.earnings,
        analysts: extra.get(s)?.analysts || null,
        headlines: (extra.get(s)?.news || []).slice(0, 4).map((n: any) => n.headline),
      }
    })
    const prompt = `You are an equity research analyst writing short briefs for a private investor who likes tech, niche and higher-risk growth stocks. Market regime: ${reg.label} (SPY 1m ${pct(reg.spyR21)}, ${Math.round(reg.breadth * 100)}% of stocks above their 50-day MA).
The entry, stop and target levels are computed elsewhere by fixed rules — do NOT give buy/sell/wait advice and no price targets. Your job is the STORY: what the company does, why the stock is moving, what could go right and wrong.
Be honest and specific, use the headlines / business facts / analyst counts given, never invent numbers.
"story" grades how solid the reason behind the move is: "STRONG" = real, ongoing business driver (growth, contracts, sector tailwind); "OK" = plausible but unproven; "WEAK" = no visible driver; "RED-FLAG" = looks like hype, dilution, a one-off headline or a buyout already priced in.
Return ONLY JSON: {"briefs":[{"symbol":"...","thesis":"2 sentences: what the company does and why the stock is moving","catalyst":"concrete upcoming/recent catalyst or 'none visible'","risks":"1-2 key risks","upside":"1 sentence: what would have to happen for a big move up","story":"STRONG|OK|WEAK|RED-FLAG"}]}

DATA:
${JSON.stringify(payload)}`
    try {
      const r = await fetch('https://api.anthropic.com/v1/messages', {
        method: 'POST',
        headers: { 'x-api-key': ANTHROPIC_KEY, 'anthropic-version': '2023-06-01', 'content-type': 'application/json' },
        body: JSON.stringify({ model: 'claude-haiku-4-5', max_tokens: 5000, messages: [{ role: 'user', content: prompt }] }),
      })
      const j = await r.json()
      const m = String(j?.content?.[0]?.text || '').match(/\{[\s\S]*\}/)
      if (m) for (const b of JSON.parse(m[0]).briefs || []) briefs[b.symbol] = b
    } catch { briefs = {} }
  }

  const toPick = (lens: LensKey) => (x: any, i: number) => ({
    rank: i + 1, symbol: x.f.symbol, score: x.score, price: x.f.price, chg1: x.f.chg1,
    name: x.p?.name || null, sector: x.p?.sector || null, industry: x.p?.industry || null, mktCap: x.p?.mktCap || null, country: x.p?.country || null,
    description: x.p?.description || null, website: x.p?.website || null, growth: x.growth, theme: THEMES[x.f.symbol] || null,
    factors: {
      rs: x.f.rs, r5: x.f.r5, r21: x.f.r21, r63: x.f.r63, r126: x.f.r126, r252: x.f.r252, distHigh: x.f.distHigh, volRatio: x.f.volRatio,
      tight: x.f.tight, atrPct: x.f.atrPct, dollarVol: x.f.dollarVol, aboveMa20: x.f.price > x.f.ma20, ma20AboveMa50: x.f.ma20 > x.f.ma50, extended: x.f.extended,
      rsi2: x.f.rsi2, belowBand: x.f.price < x.f.bbLo,
    },
    levels: { ma10: x.f.ma10, ma20: x.f.ma20, ma50: x.f.ma50, low10: x.f.low10, atr14: x.f.atr14, high60: x.f.high60 },
    plan: tradePlan(x.f, lens),
    closes: x.f.closes,
    brief: briefs[x.f.symbol] || null,
    news: extra.get(x.f.symbol)?.news || [],
    earnings: extra.get(x.f.symbol)?.earnings || null,
    analysts: extra.get(x.f.symbol)?.analysts || null,
  })
  const lenses = Object.fromEntries(ranked.map(l => [l.key, l.rows.map(toPick(l.key))])) as Record<LensKey, any[]>

  const result = { day, generatedAt: new Date().toISOString(), regime: reg, universe: factors.length, picks: lenses.momentum, lenses }

  await supa.from('radar_scans').upsert({ day, result })
  // track record: top 10 momentum + top 5 of every other lens (one row per stock and day)
  const tracked = new Map<string, any>()
  for (const [key, n] of [['momentum', 10], ['tech', 5], ['risk', 5], ['dip', 5]] as [LensKey, number][])
    for (const p of lenses[key].slice(0, n))
      if (!tracked.has(p.symbol)) tracked.set(p.symbol, { day, symbol: p.symbol, rank: p.rank, score: p.score, price: p.price, verdict: `${key.toUpperCase()} · ${p.plan?.label || ''}` })
  await supa.from('radar_picks').upsert(Array.from(tracked.values()))
  return NextResponse.json(result)
}

const pct = (x: number | null | undefined) => x == null || !isFinite(x) ? null : `${x >= 0 ? '+' : ''}${(x * 100).toFixed(1)}%`
