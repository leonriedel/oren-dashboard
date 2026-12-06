import { createClient, type SupabaseClient } from '@supabase/supabase-js'

// RADAR AI v2 · engine: market history (Massive grouped daily), factors, scoring, fundamentals.

const SUPA_URL = process.env.NEXT_PUBLIC_SUPABASE_URL!
const SUPA_KEY = process.env.SUPABASE_SERVICE_ROLE_KEY || process.env.SUPABASE_SECRET_KEY!
export const POLYGON_KEY = process.env.POLYGON_API_KEY || process.env.MASSIVE_API_KEY || ''
export const FMP_KEY = process.env.FMP_API_KEY || ''
export const FINNHUB_KEY = process.env.FINNHUB_API_KEY || ''
export const ANTHROPIC_KEY = process.env.ANTHROPIC_API_KEY || ''

export const RECENT_DAYS = 72          // weekdays of recent history (≈ 69 trading days)
export const SYMBOL_RE = /^[A-Z]{1,5}$/

export function db(): SupabaseClient { return createClient(SUPA_URL, SUPA_KEY) }

export async function requireAdmin(req: Request): Promise<boolean> {
  const h = req.headers.get('authorization') || ''
  const token = h.startsWith('Bearer ') ? h.slice(7) : ''
  if (!token) return false
  const { data } = await db().auth.getUser(token)
  const u = data?.user
  return !!u && (u.app_metadata?.role || u.user_metadata?.role) === 'admin'
}

// ─── dates ───
const iso = (d: Date) => d.toISOString().slice(0, 10)
const isWeekday = (d: Date) => d.getUTCDay() !== 0 && d.getUTCDay() !== 6
const prevWeekday = (d: Date) => { const x = new Date(d); do { x.setUTCDate(x.getUTCDate() - 1) } while (!isWeekday(x)); return x }

/** Latest US session whose daily bars should be published (after ~18:30 New York time). */
export function latestSession(now = new Date()): Date {
  const ny = new Date(now.toLocaleString('en-US', { timeZone: 'America/New_York' }))
  let d = new Date(Date.UTC(ny.getFullYear(), ny.getMonth(), ny.getDate()))
  const afterClose = ny.getHours() * 60 + ny.getMinutes() >= 18 * 60 + 30
  if (!afterClose || !isWeekday(d)) d = prevWeekday(d)
  return d
}

/** Days we need: recent weekdays + lookback groups (~6 and ~12 months, 4 candidate weekdays each). */
export function neededDays(now = new Date()): { recent: string[]; lookbacks: string[][] } {
  const last = latestSession(now)
  const recent: string[] = []
  let d = new Date(last)
  for (let i = 0; i < RECENT_DAYS; i++) { recent.push(iso(d)); d = prevWeekday(d) }
  const group = (daysBack: number) => {
    let x = new Date(last); x.setUTCDate(x.getUTCDate() - daysBack)
    if (!isWeekday(x)) x = prevWeekday(x)
    const out = [iso(x)]; for (let i = 0; i < 3; i++) { x = prevWeekday(x); out.push(iso(x)) }
    return out
  }
  return { recent, lookbacks: [group(182), group(365)] }
}

// ─── Massive / Polygon grouped daily ───
export async function fetchGrouped(day: string): Promise<{ trading: boolean; data: Record<string, number[]> } | null> {
  const paths = [`https://api.polygon.io`, `https://api.massive.com`]
  for (const base of paths) {
    try {
      const r = await fetch(`${base}/v2/aggs/grouped/locale/us/market/stocks/${day}?adjusted=true&apiKey=${POLYGON_KEY}`, { cache: 'no-store' })
      if (r.status === 429) throw new Error('rate-limit')
      if (r.status === 401 || r.status === 403) throw new Error(`auth ${r.status}: ${(await r.text()).slice(0, 160)}`)
      if (!r.ok) continue
      const j = await r.json()
      const rows: any[] = j.results || []
      const data: Record<string, number[]> = {}
      for (const x of rows) {
        if (!SYMBOL_RE.test(x.T) || !x.c || x.c < 1 || x.c * x.v < 300_000) continue
        data[x.T] = [round(x.o), round(x.h), round(x.l), round(x.c), Math.round(x.v)]
      }
      return { trading: rows.length > 0, data }
    } catch (e: any) {
      if (/rate-limit|auth/.test(String(e?.message))) throw e
    }
  }
  return null
}
const round = (n: number) => Math.round(n * 10000) / 10000

// ─── history loading ───
export type Bar = [number, number, number, number, number] // o h l c v
export type History = { days: string[]; bars: Map<string, (Bar | null)[]>; lookback: Map<string, number>[] }

export async function loadHistory(supa: SupabaseClient): Promise<History> {
  const { recent, lookbacks } = neededDays()
  const all = [...recent, ...lookbacks.flat()]
  const { data } = await supa.from('radar_snap').select('day,trading,data').in('day', all)
  const byDay = new Map<string, any>((data || []).map(r => [r.day, r]))
  const tradingRecent = recent.filter(d => byDay.get(d)?.trading).reverse() // chronological
  const bars = new Map<string, (Bar | null)[]>()
  tradingRecent.forEach((d, i) => {
    const snap = byDay.get(d).data || {}
    for (const sym in snap) {
      let arr = bars.get(sym)
      if (!arr) { arr = new Array(tradingRecent.length).fill(null); bars.set(sym, arr) }
      arr[i] = snap[sym]
    }
  })
  const lookback = lookbacks.map(group => {
    const day = group.find(d => byDay.get(d)?.trading)
    const m = new Map<string, number>()
    if (day) { const snap = byDay.get(day).data || {}; for (const s in snap) m.set(s, snap[s][3]) }
    return m
  })
  return { days: tradingRecent, bars, lookback }
}

// ─── indicators ───
const avg = (a: number[]) => a.reduce((s, x) => s + x, 0) / Math.max(a.length, 1)
const sma = (c: number[], n: number) => c.length >= n ? avg(c.slice(-n)) : NaN
function atr(b: Bar[], n: number) {
  if (b.length < n + 1) return NaN
  const tr: number[] = []
  for (let i = b.length - n; i < b.length; i++) { const [, h, l] = b[i]; const pc = b[i - 1][3]; tr.push(Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc))) }
  return avg(tr)
}

/** Wilder RSI (same formula as Edgar's labs). */
function rsi(c: number[], n: number) {
  if (c.length < n + 2) return NaN
  let up = 0, dn = 0
  for (let i = 1; i < c.length; i++) {
    const d = c[i] - c[i - 1]
    up = up + (Math.max(d, 0) - up) / n
    dn = dn + (Math.max(-d, 0) - dn) / n
  }
  return dn === 0 ? 100 : 100 - 100 / (1 + up / dn)
}

export type Factors = {
  symbol: string; price: number; chg1: number; r5: number; r21: number; r63: number; r126: number | null; r252: number | null
  ma20: number; ma50: number; high60: number; distHigh: number; volRatio: number; dollarVol: number; atr14: number; atrPct: number; tight: number
  low10: number; extended: boolean; rs: number; tech: number; closes: number[]
  ma10: number; bbLo: number; rsi2: number
}

export function computeFactors(h: History): Factors[] {
  const out: Factors[] = []
  const n = h.days.length
  if (n < 55) return out
  h.bars.forEach((arr, sym) => {
    const present = arr.filter(Boolean) as Bar[]
    if (present.length < Math.min(55, n - 5) || !arr[n - 1]) return
    const b = present
    const c = b.map(x => x[3]), v = b.map(x => x[4])
    const price = c[c.length - 1]
    if (price < 3) return
    const dollarVol = avg(b.slice(-20).map(x => x[3] * x[4]))
    if (dollarVol < 5_000_000) return
    const ret = (k: number) => c.length > k ? price / c[c.length - 1 - k] - 1 : NaN
    const r63 = c.length > 63 ? ret(63) : ret(c.length - 1)
    const l126 = h.lookback[0].get(sym), l252 = h.lookback[1].get(sym)
    const high60 = Math.max(...b.slice(-60).map(x => x[1]))
    const a14 = atr(b, 14), a10 = atr(b, 10), a50 = atr(b, Math.min(50, b.length - 1))
    const ma20 = sma(c, 20), ma50 = sma(c, 50)
    const r5 = ret(5), chg1 = ret(1)
    const last20 = c.slice(-20), m20 = avg(last20)
    const sd20 = Math.sqrt(avg(last20.map(x => (x - m20) ** 2)))
    out.push({
      symbol: sym, price, chg1, r5, r21: ret(21), r63, r126: l126 ? price / l126 - 1 : null, r252: l252 ? price / l252 - 1 : null,
      ma20, ma50, high60, distHigh: price / high60 - 1, volRatio: avg(v.slice(-5)) / Math.max(avg(v.slice(-50)), 1), dollarVol,
      atr14: a14, atrPct: a14 / price, tight: a10 / a50, low10: Math.min(...b.slice(-10).map(x => x[2])),
      extended: price > ma20 * 1.2 || r5 > 0.25 || chg1 > 0.12, rs: 0, tech: 0, closes: c.slice(-60),
      ma10: sma(c, 10), bbLo: ma20 - 1.75 * sd20, rsi2: rsi(c, 2),
    })
  })
  // relative strength percentile
  const raw = out.map(f => 0.2 * (f.r21 || 0) + 0.4 * (f.r63 || 0) + 0.4 * (f.r126 ?? f.r63 ?? 0))
  const sorted = [...raw].sort((a, b) => a - b)
  out.forEach((f, i) => {
    f.rs = Math.round((lowerBound(sorted, raw[i]) / Math.max(sorted.length - 1, 1)) * 99)
    f.tech = techScore(f)
  })
  return out
}
function lowerBound(a: number[], x: number) { let lo = 0, hi = a.length; while (lo < hi) { const m = (lo + hi) >> 1; if (a[m] < x) lo = m + 1; else hi = m } return lo }

export function techScore(f: Factors) {
  let s = f.rs * 0.35
  s += (f.price > f.ma20 ? 8 : 0) + (f.ma20 > f.ma50 ? 8 : 0) + (f.price > f.ma50 ? 4 : 0)
  s += f.distHigh >= -0.05 ? 15 : f.distHigh >= -0.12 ? 8 : 0
  s += f.volRatio >= 2 ? 12 : f.volRatio >= 1.4 ? 7 : 0
  s += f.tight < 0.75 ? 8 : f.tight < 0.9 ? 4 : 0
  if (f.extended) s -= 15
  return s
}

export function finalScore(f: Factors, mktCap: number | null, growth: number | null) {
  let s = f.tech
  if (mktCap != null) s += mktCap < 300e6 ? -5 : mktCap <= 3e9 ? 10 : mktCap <= 10e9 ? 5 : -15
  if (growth != null) s += growth >= 0.4 ? 10 : growth >= 0.2 ? 5 : growth < 0 ? -5 : 0
  return Math.max(0, Math.min(100, Math.round(s)))
}

// ─── fundamentals (FMP, cached) ───
export async function getFundamentals(supa: SupabaseClient, symbols: string[], wantGrowth: Set<string>) {
  const { data: cached } = await supa.from('radar_profiles').select('*').in('symbol', symbols)
  const map = new Map<string, any>((cached || []).map(r => [r.symbol, r]))
  const now = Date.now()
  const stale = (t: string | null, days: number) => !t || now - new Date(t).getTime() > days * 86400000
  const jobs = symbols.map(sym => async () => {
    const row = map.get(sym) || { symbol: sym, profile: null, growth: null, profile_at: null, growth_at: null }
    let changed = false
    if (FMP_KEY && stale(row.profile_at, 7)) {
      try {
        const r = await fetch(`https://financialmodelingprep.com/stable/profile?symbol=${sym}&apikey=${FMP_KEY}`, { cache: 'no-store' })
        const j = await r.json()
        const p = Array.isArray(j) ? j[0] : null
        if (p) { row.profile = { name: p.companyName, mktCap: p.marketCap ?? p.mktCap, sector: p.sector, industry: p.industry, country: p.country, exchange: p.exchange || p.exchangeShortName, isEtf: !!p.isEtf, isFund: !!p.isFund, description: String(p.description || '').slice(0, 600), website: p.website, ipoDate: p.ipoDate, image: p.image }; row.profile_at = new Date().toISOString(); changed = true }
      } catch { /* noop */ }
    }
    if (FMP_KEY && wantGrowth.has(sym) && stale(row.growth_at, 30)) {
      try {
        const r = await fetch(`https://financialmodelingprep.com/stable/income-statement?symbol=${sym}&limit=2&apikey=${FMP_KEY}`, { cache: 'no-store' })
        const j = await r.json()
        if (Array.isArray(j) && j.length >= 2 && j[1].revenue > 0) row.growth = j[0].revenue / j[1].revenue - 1
        row.growth_at = new Date().toISOString(); changed = true
      } catch { /* noop */ }
    }
    if (changed) await supa.from('radar_profiles').upsert(row)
    map.set(sym, row)
  })
  await pool(jobs, 6)
  return map
}

export async function pool(jobs: (() => Promise<void>)[], n: number) {
  let i = 0
  await Promise.all(Array.from({ length: n }, async () => { while (i < jobs.length) { const j = jobs[i++]; await j() } }))
}

export async function companyNews(symbol: string, days = 10) {
  if (!FINNHUB_KEY) return []
  const to = new Date(), from = new Date(Date.now() - days * 86400000)
  try {
    const r = await fetch(`https://finnhub.io/api/v1/company-news?symbol=${symbol}&from=${iso(from)}&to=${iso(to)}&token=${FINNHUB_KEY}`, { cache: 'no-store' })
    const j = await r.json()
    return (Array.isArray(j) ? j : []).slice(0, 6).map((n: any) => ({ headline: n.headline, source: n.source, url: n.url, datetime: n.datetime }))
  } catch { return [] }
}

export async function nextEarnings(symbol: string) {
  if (!FINNHUB_KEY) return null
  const from = new Date(), to = new Date(Date.now() + 75 * 86400000)
  try {
    const r = await fetch(`https://finnhub.io/api/v1/calendar/earnings?symbol=${symbol}&from=${iso(from)}&to=${iso(to)}&token=${FINNHUB_KEY}`, { cache: 'no-store' })
    const j = await r.json()
    return j?.earningsCalendar?.[0]?.date || null
  } catch { return null }
}

export function regime(h: History, factors: Factors[]) {
  const spy = h.bars.get('SPY')?.filter(Boolean) as Bar[] | undefined
  let label = 'UNKNOWN', spyAbove50 = false, spyR21 = 0
  if (spy && spy.length >= 50) {
    const c = spy.map(x => x[3]); const p = c[c.length - 1]
    const m20 = sma(c, 20), m50 = sma(c, 50)
    spyAbove50 = p > m50; spyR21 = p / c[c.length - 22] - 1
    label = p > m50 && m20 > m50 ? 'RISK-ON' : p < m50 && m20 < m50 ? 'RISK-OFF' : 'CAUTION'
  }
  const breadth = factors.length ? factors.filter(f => f.price > f.ma50).length / factors.length : 0
  return { label, spyAbove50, spyR21, breadth }
}


// ─── lenses: different ways to look at the same market ───
export type LensKey = 'momentum' | 'tech' | 'risk' | 'dip'

/** Curated tech & niche themes (ticker → theme). Unknown or delisted symbols are simply ignored. */
const THEME_LISTS: Record<string, string> = {
  'AI · CHIPS': 'NVDA AMD AVGO TSM MU MRVL ARM ASML LRCX AMAT KLAC ALAB CRDO SMCI ANET CLS VRT COHR LITE AMKR ONTO CAMT NVMI ACLS AEHR WOLF SITM MPWR RMBS LSCC NVTS',
  'AI · SOFTWARE': 'PLTR SNOW DDOG NET MDB CRWD ZS PANW S OKTA NOW HUBS TEAM PATH AI SOUN BBAI APP TTD DUOL GTLB CFLT ESTC IOT TEM NBIS CRWV RBRK TWLO DOCN FROG BRZE',
  'QUANTUM': 'IONQ RGTI QBTS QUBT ARQQ',
  'SPACE · DEFENSE TECH': 'RKLB ASTS LUNR RDW PL SPIR BKSY KTOS AVAV ACHR JOBY ONDS RCAT UMAC KRMN',
  'NUCLEAR · POWER': 'OKLO SMR NNE CEG VST TLN CCJ LEU UEC BWXT GEV BE FLNC EOSE PLUG ENPH FSLR',
  'ROBOTICS · EV': 'TSLA SERV SYM RIVN LCID MBLY OUST AEVA PONY WRD ISRG PRCT',
  'CRYPTO · FINTECH': 'COIN MSTR HOOD SOFI AFRM UPST MARA RIOT CLSK IREN CIFR WULF HUT CORZ GLXY XYZ PYPL TOST NU DAVE',
  'BIOTECH · HEALTH TECH': 'HIMS CRSP NTLA BEAM RXRX TWST MRNA VKTX SMMT INSM EXAS NTRA GH DOCS OSCR TMDX',
  'CONSUMER TECH': 'RDDT RBLX SPOT UBER DASH ABNB SHOP PINS SNAP CVNA CART GRAB SE MELI',
}
export const THEMES: Record<string, string> = {}
for (const [theme, list] of Object.entries(THEME_LISTS)) for (const s of list.split(' ')) if (!THEMES[s]) THEMES[s] = theme

export const isTrend = (f: Factors) => f.price > f.ma20 && f.ma20 > f.ma50
export const isDip = (f: Factors) => f.price < f.bbLo || f.rsi2 < 5
const upLong = (f: Factors) => f.r126 != null && f.r126 > 0.05 && (f.r252 == null || f.r252 > 0)

/** Pre-ranked candidates for one lens (before fundamentals / ETF filter). */
export function lensCandidates(factors: Factors[], lens: LensKey, n: number): { f: Factors; base: number }[] {
  let rows: { f: Factors; base: number }[]
  if (lens === 'tech') {
    rows = factors.filter(f => THEMES[f.symbol]).map(f => ({ f, base: f.tech + (f.extended ? 8 : 0) }))
  } else if (lens === 'risk') {
    rows = factors.filter(f => f.atrPct >= 0.045 && f.rs >= 70 && f.price > f.ma50)
      .map(f => ({ f, base: f.tech + (f.extended ? 15 : 0) + Math.min(20, f.atrPct * 250) }))
  } else if (lens === 'dip') {
    rows = factors.filter(f => upLong(f) && isDip(f) && f.price >= 5 && f.dollarVol >= 20_000_000)
      .map(f => ({ f, base: (f.price < f.bbLo ? 60 + Math.min(30, ((f.bbLo - f.price) / f.price) * 600) : 40 + (5 - Math.min(5, f.rsi2)) * 3) + Math.min(10, f.rs / 10) }))
  } else {
    rows = factors.map(f => ({ f, base: f.tech }))
  }
  return rows.sort((a, b) => b.base - a.base).slice(0, n)
}

export function lensScore(lens: LensKey, base: number, f: Factors, mktCap: number | null, growth: number | null) {
  if (lens === 'momentum') return finalScore(f, mktCap, growth)
  let s = base
  if (growth != null) s += growth >= 0.4 ? 8 : growth >= 0.2 ? 4 : growth < 0 ? -4 : 0
  if (lens === 'risk' && mktCap != null) s += mktCap < 2e9 ? 5 : mktCap > 20e9 ? -10 : 0
  return Math.max(0, Math.min(100, Math.round(s)))
}

export type Plan = { kind: 'BREAKOUT' | 'PULLBACK' | 'LIMIT' | 'DIP' | 'NONE'; label: string; order: string; entry: number | null; stop: number | null; target: number | null; note: string }
const r2 = (x: number) => Math.round(x * 100) / 100

/** Rule-based trade plan: always concrete levels, the same rules for every stock (no opinion involved). */
export function tradePlan(f: Factors, lens: LensKey): Plan {
  const a = f.atr14
  if (lens === 'dip') {
    const lim = r2(f.price * 1.03)
    return { kind: 'DIP', label: 'DIP SETUP', order: `Buy at the next open, limit ${lim.toFixed(2)} (skip if it opens more than 3 % higher)`, entry: r2(f.price), stop: r2(f.price * 0.75), target: r2(Math.max(f.ma10, f.price * 1.01)),
      note: 'Edgar\'s rule: sell at the next open once the close is above the 10-day average, or after 12 trading days. The stop at −25 % is only an emergency exit.' }
  }
  if (!(f.price > f.ma50)) return { kind: 'NONE', label: 'NO SETUP', order: 'Below the 50-day average — no entry by the rules', entry: null, stop: null, target: null, note: `Comes back when it closes above ${f.ma50.toFixed(2)}.` }
  const mk = (kind: Plan['kind'], label: string, order: string, entry: number, note: string): Plan => {
    const stop = r2(Math.max(entry - 2 * a, entry * 0.75))
    return { kind, label, order, entry: r2(entry), stop, target: r2(entry + 2 * (entry - stop)), note }
  }
  if (f.extended || f.price > f.ma20 * 1.08)
    return mk('LIMIT', 'LIMIT ORDER', `Limit buy at ${(f.ma20 * 1.02).toFixed(2)} (near the 20-day average), good till cancelled`, f.ma20 * 1.02, 'Ran too far too fast. The rule does not chase: it waits with a resting order where the trend support is.')
  if (f.distHigh >= -0.04 && isTrend(f))
    return mk('BREAKOUT', 'BUY TRIGGER', `Buy-stop at ${(f.high60 * 1.002).toFixed(2)} (just above the 60-day high)`, f.high60 * 1.002, 'Only fills if the stock actually breaks out. In a weak market more breakouts fail — the stop limits that.')
  if (isTrend(f))
    return mk('PULLBACK', 'ENTRY ZONE', `Buy around ${f.price.toFixed(2)} (pullback inside an uptrend)`, f.price, 'Price is resting near its 20-day average while the trend is up.')
  return mk('LIMIT', 'LIMIT ORDER', `Buy-stop at ${(f.ma20 * 1.005).toFixed(2)} (back above the 20-day average)`, f.ma20 * 1.005, 'Trend is paused. The order only fills if the stock reclaims its 20-day average.')
}

/** Finnhub analyst recommendation trend (latest month). null when unavailable. */
export async function analystTrend(symbol: string): Promise<{ buy: number; hold: number; sell: number; period: string } | null> {
  if (!FINNHUB_KEY) return null
  try {
    const r = await fetch(`https://finnhub.io/api/v1/stock/recommendation?symbol=${symbol}&token=${FINNHUB_KEY}`, { cache: 'no-store' })
    const j = await r.json()
    const x = Array.isArray(j) ? j[0] : null
    if (!x) return null
    const buy = (x.strongBuy || 0) + (x.buy || 0), sell = (x.strongSell || 0) + (x.sell || 0), hold = x.hold || 0
    return buy + hold + sell > 0 ? { buy, hold, sell, period: x.period } : null
  } catch { return null }
}
