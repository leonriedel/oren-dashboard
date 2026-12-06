'use client'
import { useEffect, useState } from 'react'
import { authFetch } from '@/lib/authFetch'

type Bucket = { key: string; label: string; pnl: number; trades: number; wins: number }
type Data = {
  available: boolean
  week: { pnl: number; trades: number }
  month: { pnl: number; trades: number }
  total: { pnl: number; trades: number; wins: number }
  open: { unrealized: number; positions: number; asOf: string | null }
  nav: number
  weeks: Bucket[]
  months: Bucket[]
}

const GOLD = '#f1d78e', DIM = 'rgba(227,174,28,0.55)', LINE = 'rgba(227,174,28,0.28)', UP = '#34d399', DOWN = '#ff5555'
const money = (v: number) => `${v >= 0 ? '+' : '−'}$${Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
const col = (v: number) => (v > 0 ? UP : v < 0 ? DOWN : '#f4dfa4')

export default function PnlPeriods() {
  const [d, setD] = useState<Data | null>(null)

  useEffect(() => {
    const load = async () => {
      const r = await authFetch('/api/edgar/scalper/periods').then(r => r.json()).catch(() => null)
      if (r?.available) setD(r)
    }
    load()
    const id = setInterval(load, 60_000)
    return () => clearInterval(id)
  }, [])

  const Kpi = ({ label, value, sub }: { label: string; value: number; sub: string }) => (
    <div style={{ padding: '12px 14px', borderRight: '1px solid rgba(227,174,28,0.1)', flex: '1 1 150px', minWidth: 0 }}>
      <div style={{ fontSize: 8, letterSpacing: 2, color: DIM }}>{label}</div>
      <div style={{ fontSize: 20, color: col(value), fontWeight: 700, marginTop: 4 }}>{money(value)}</div>
      <div style={{ fontSize: 9, color: DIM, marginTop: 3 }}>{sub}</div>
    </div>
  )

  const Table = ({ title, rows, empty }: { title: string; rows: Bucket[]; empty: string }) => {
    const max = Math.max(1, ...rows.map(r => Math.abs(r.pnl)))
    return (
      <div style={{ flex: '1 1 320px', minWidth: 0, borderRight: '1px solid rgba(227,174,28,0.1)' }}>
        <div style={{ padding: '8px 12px', fontSize: 9, letterSpacing: 2.5, color: GOLD, fontWeight: 700, borderBottom: '1px solid rgba(227,174,28,0.12)' }}>{title}</div>
        {rows.length === 0 && <div style={{ padding: 16, fontSize: 10, color: 'rgba(227,174,28,0.4)' }}>{empty}</div>}
        {rows.map(r => (
          <div key={r.key} style={{ display: 'grid', gridTemplateColumns: '120px 1fr 86px 70px', gap: 8, alignItems: 'center', padding: '5px 12px', fontSize: 10, borderBottom: '1px solid rgba(227,174,28,0.06)' }}>
            <span style={{ color: '#f4dfa4' }}>{r.label}</span>
            <span style={{ height: 6, background: 'rgba(227,174,28,0.08)', position: 'relative' }}>
              <span style={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: `${Math.abs(r.pnl) / max * 100}%`, background: col(r.pnl), opacity: 0.75 }} />
            </span>
            <span style={{ textAlign: 'right', color: col(r.pnl), fontWeight: 700 }}>{money(r.pnl)}</span>
            <span style={{ textAlign: 'right', color: DIM, fontSize: 9 }}>{r.trades} trade{r.trades === 1 ? '' : 's'} · {r.wins}W</span>
          </div>
        ))}
      </div>
    )
  }

  return (
    <div style={{ background: 'rgba(0, 10, 5, 0.78)', border: `1px solid ${LINE}`, borderRadius: 2, fontFamily: '"Space Mono", monospace', color: '#e3ae1c' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', padding: '8px 12px', borderBottom: `1px solid ${LINE}`, background: 'rgba(227,174,28,0.08)' }}>
        <span style={{ fontSize: 10, letterSpacing: 2.5, color: GOLD, fontWeight: 700 }}>▸ GEWINN · WOCHE &amp; MONAT</span>
        <span style={{ fontSize: 9, color: DIM, letterSpacing: 1.5 }}>abgeschlossene Trades · USD</span>
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', borderBottom: '1px solid rgba(227,174,28,0.12)' }}>
        <Kpi label="DIESE WOCHE" value={d?.week.pnl || 0} sub={`${d?.week.trades || 0} Trades`} />
        <Kpi label="DIESER MONAT" value={d?.month.pnl || 0} sub={`${d?.month.trades || 0} Trades`} />
        <Kpi label="GESAMT SEIT START" value={d?.total.pnl || 0} sub={d && d.total.trades ? `${d.total.trades} Trades · ${Math.round(d.total.wins / d.total.trades * 100)}% im Plus` : 'noch kein Trade abgeschlossen'} />
        <Kpi label="OFFEN (NOCH NICHT VERKAUFT)" value={d?.open.unrealized || 0} sub={`${d?.open.positions || 0} Positionen`} />
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap' }}>
        <Table title="WOCHEN" rows={d?.weeks || []} empty="erscheint nach dem ersten Verkauf" />
        <Table title="MONATE" rows={d?.months || []} empty="erscheint nach dem ersten Verkauf" />
      </div>
    </div>
  )
}
