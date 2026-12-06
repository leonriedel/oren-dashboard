'use client'
import { useEffect, useState } from 'react'
import { authFetch } from '@/lib/authFetch'

type Trade = {
  id: string
  opened_at: string
  symbol: string
  side: string
  size: number
  entry: number
  sl: number | null
  tp: number | null
  dry_run: boolean
}

export default function OpenPositions() {
  const [positions, setPositions] = useState<Trade[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const load = async () => {
      const r = await authFetch('/api/edgar/scalper/positions').then(r => r.json()).catch(() => ({}))
      setPositions(r.positions || [])
      setLoading(false)
    }
    load()
    const id = setInterval(load, 15_000)
    return () => clearInterval(id)
  }, [])

  return (
    <div style={{
      background: 'rgba(0, 10, 5, 0.78)',
      border: '1px solid rgba(227,174,28, 0.28)',
      borderRadius: 2,
      fontFamily: '"Space Mono", monospace',
      color: '#e3ae1c',
    }}>
      <div style={{
        display: 'flex', justifyContent: 'space-between',
        padding: '8px 12px',
        borderBottom: '1px solid rgba(227,174,28, 0.28)',
        background: 'rgba(227,174,28, 0.08)',
      }}>
        <span style={{ fontSize: 10, letterSpacing: 2.5, color: '#f1d78e', fontWeight: 700 }}>
          ▸ OPEN POSITIONS
        </span>
        <span style={{ fontSize: 9, letterSpacing: 2, color: 'rgba(227,174,28,0.5)' }}>
          {positions.length}
        </span>
      </div>

      <div style={{ padding: '2px 0' }}>
        {loading && (
          <div style={{ padding: 16, textAlign: 'center', color: 'rgba(227,174,28,0.4)', fontSize: 10 }}>
            loading…
          </div>
        )}
        {!loading && positions.length === 0 && (
          <div style={{ padding: 16, textAlign: 'center', color: 'rgba(227,174,28,0.4)', fontSize: 10 }}>
            flat · no open positions
          </div>
        )}
        {positions.map(p => {
          const long = p.side === 'LONG'
          return (
            <div key={p.id} style={{
              display: 'grid',
              gridTemplateColumns: '80px 60px 70px 1fr 50px',
              gap: 8,
              padding: '6px 12px',
              borderBottom: '1px solid rgba(227,174,28,0.06)',
              fontSize: 10,
              alignItems: 'center',
            }}>
              <span style={{ color: '#f4dfa4', fontWeight: 700 }}>{p.symbol}</span>
              <span style={{ color: long ? '#e3ae1c' : '#ff5555', fontWeight: 700 }}>{p.side}</span>
              <span style={{ color: 'rgba(244,223,164,0.7)' }}>{p.size} u</span>
              <span style={{ color: 'rgba(227,174,28,0.6)', fontSize: 9 }}>
                E {p.entry.toFixed(2)} · SL {p.sl?.toFixed(2) || '—'} · TP {p.tp?.toFixed(2) || '—'}
              </span>
              <span style={{ textAlign: 'right', fontSize: 8, color: p.dry_run ? '#ffd080' : '#e3ae1c' }}>
                {p.dry_run ? 'SIM' : 'LIVE'}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}
