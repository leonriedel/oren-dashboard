'use client'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { createClient } from '@/lib/supabase'
import { authFetch } from '@/lib/authFetch'
import { daysBetween, eur, fmtDay, iso } from '@/lib/plan'

type Flow = { id: string; month: string | null; label: string; amount_eur: number; recurring: boolean; created_at: string }
type Goal = { id: string; kind: string; title: string; amount: number | null; due: string | null; done: boolean }

const GOLD = '#f1d78e', DIM = 'rgba(203,185,136,0.6)', TEXT = '#f4dfa4', LINE = 'rgba(236,199,99,0.14)', LINE2 = 'rgba(236,199,99,0.3)'
const MONO = 'Space Mono, monospace', RED = '#f87171', EMERALD = '#34d399'
const DEFAULT_TARGET = 30000
const inp: React.CSSProperties = { background: 'rgba(0,0,0,0.28)', border: `1px solid ${LINE2}`, borderRadius: 4, color: TEXT, padding: '8px 10px', fontSize: 13, outline: 'none', minWidth: 0, fontFamily: 'inherit' }

/** Monthly income against the Road-to-Kingdom target: recurring returns, both bots, manual entries — and the gap. */
export default function IncomeCockpit({ userId, summary }: { userId: string | null; summary: any }) {
  const supabase = useMemo(() => createClient(), [])
  const today = iso(new Date()), month = today.slice(0, 7) + '-01'
  const [flows, setFlows] = useState<Flow[]>([])
  const [goals, setGoals] = useState<Goal[]>([])
  const [edgarUsd, setEdgarUsd] = useState<number | null>(null)
  const [needsSql, setNeedsSql] = useState(false)
  const [f, setF] = useState({ label: '', amount: '', recurring: true, expense: false })
  const [m, setM] = useState({ title: '', due: '2027-05-01' })
  const [editTarget, setEditTarget] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!userId) return
    const [a, b] = await Promise.all([
      supabase.from('cash_flow').select('id,month,label,amount_eur,recurring,created_at').eq('user_id', userId).order('created_at'),
      supabase.from('rtk_goals').select('id,kind,title,amount,due,done').eq('user_id', userId).order('due'),
    ])
    if (a.error || b.error) { setNeedsSql(/relation|does not exist|schema cache/i.test((a.error || b.error)!.message)); return }
    setNeedsSql(false); setFlows((a.data || []) as Flow[]); setGoals((b.data || []) as Goal[])
  }, [supabase, userId])
  useEffect(() => { load() }, [load])
  useEffect(() => { authFetch('/api/edgar/scalper/periods').then(r => r.json()).then(j => setEdgarUsd(j?.available ? j.month?.pnl || 0 : null)).catch(() => setEdgarUsd(null)) }, [])

  const targetRow = goals.find(g => g.kind === 'target')
  const target = Number(targetRow?.amount) || DEFAULT_TARGET
  const fx = Number(summary?.fx?.usd_eur) || 0.92
  const tracked = Number(summary?.user_tracked?.monthly) || 0
  const wal = summary?.live_sources?.waldemar?.available ? Number(summary.live_sources.waldemar.month_eur) || 0 : null
  const edgar = edgarUsd == null ? null : edgarUsd * fx
  const active = flows.filter(x => x.recurring || x.month === month)
  const manual = active.reduce((s, x) => s + Number(x.amount_eur), 0)
  const total = tracked + (wal || 0) + (edgar || 0) + manual
  const gap = target - total
  const pct = Math.max(0, Math.min(100, target ? total / target * 100 : 0))
  const milestones = goals.filter(g => g.kind === 'milestone')

  async function saveTarget() {
    const v = Number(String(editTarget).replace(/\./g, '').replace(',', '.'))
    setEditTarget(null)
    if (!userId || !isFinite(v) || v <= 0) return
    if (targetRow) await supabase.from('rtk_goals').update({ amount: v }).eq('id', targetRow.id)
    else await supabase.from('rtk_goals').insert({ user_id: userId, kind: 'target', title: 'Monatliches Einkommen', amount: v })
    load()
  }
  async function addFlow() {
    const v = Number(f.amount.replace(/\./g, '').replace(',', '.'))
    if (!userId || !f.label.trim() || !isFinite(v) || !v) return
    await supabase.from('cash_flow').insert({ user_id: userId, label: f.label.trim(), amount_eur: f.expense ? -Math.abs(v) : Math.abs(v), recurring: f.recurring, month: f.recurring ? null : month })
    setF({ ...f, label: '', amount: '' }); load()
  }
  async function addMilestone() {
    if (!userId || !m.title.trim()) return
    await supabase.from('rtk_goals').insert({ user_id: userId, kind: 'milestone', title: m.title.trim(), due: m.due || null })
    setM({ ...m, title: '' }); load()
  }

  const Row = ({ label, value, sub, onDelete }: { label: string; value: number | null; sub?: string; onDelete?: () => void }) => (
    <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, padding: '7px 0', borderBottom: `1px solid ${LINE}`, fontSize: 13 }}>
      <span style={{ flex: 1, color: TEXT }}>{label}{sub && <span style={{ color: DIM, fontSize: 11 }}> · {sub}</span>}</span>
      <span style={{ fontFamily: MONO, fontSize: 13, color: value == null ? DIM : value < 0 ? RED : value > 0 ? EMERALD : DIM }}>{value == null ? '—' : `${value > 0 ? '+' : ''}${eur(value)}`}</span>
      {onDelete ? <button onClick={onDelete} style={{ border: 'none', background: 'none', color: DIM, cursor: 'pointer', fontSize: 14, width: 18 }}>×</button> : <span style={{ width: 18 }} />}
    </div>
  )

  return (
    <div style={{ background: 'rgba(12,69,46,0.45)', border: `1px solid ${LINE2}`, borderRadius: 4, padding: '18px 20px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12, flexWrap: 'wrap' }}>
        <div style={{ fontFamily: MONO, fontSize: 11, letterSpacing: 3, color: GOLD, fontWeight: 700 }}>▸ EINKOMMEN · ROAD TO KINGDOM</div>
        <div style={{ fontFamily: MONO, fontSize: 10, color: DIM, letterSpacing: 1 }}>
          ZIEL PRO MONAT:{' '}
          {editTarget != null
            ? <input autoFocus value={editTarget} onChange={e => setEditTarget(e.target.value)} onBlur={saveTarget} onKeyDown={e => { if (e.key === 'Enter') saveTarget() }} style={{ ...inp, width: 90, padding: '3px 6px' }} />
            : <button onClick={() => setEditTarget(String(target))} style={{ background: 'none', border: 'none', color: GOLD, fontFamily: MONO, fontSize: 12, cursor: 'pointer', borderBottom: `1px dashed ${LINE2}`, padding: 0 }}>{eur(target)}</button>}
        </div>
      </div>

      {needsSql && <div style={{ fontSize: 13, color: TEXT, marginTop: 12 }}>Das Cockpit braucht noch seine Tabellen. Führe einmal <code>lib/sql/rtk.sql</code> im Supabase SQL Editor aus.</div>}

      <div style={{ display: 'flex', alignItems: 'baseline', gap: 14, flexWrap: 'wrap', marginTop: 14 }}>
        <span style={{ fontSize: 34, fontWeight: 300, color: TEXT }}>{eur(total)}</span>
        <span style={{ fontSize: 13, color: DIM }}>diesen Monat bisher · {pct.toFixed(0)} % vom Ziel</span>
        <span style={{ marginLeft: 'auto', fontFamily: MONO, fontSize: 13, color: gap > 0 ? RED : EMERALD }}>{gap > 0 ? `LÜCKE ${eur(gap)}` : `ZIEL ERREICHT +${eur(-gap)}`}</span>
      </div>
      <div style={{ height: 8, background: 'rgba(0,0,0,0.3)', borderRadius: 4, overflow: 'hidden', marginTop: 10, border: `1px solid ${LINE}` }}>
        <div style={{ width: `${pct}%`, height: '100%', background: `linear-gradient(90deg, ${EMERALD}, ${GOLD})`, transition: 'width .4s' }} />
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: 24, marginTop: 18 }}>
        <div>
          <div style={{ fontFamily: MONO, fontSize: 9, letterSpacing: 2, color: DIM, marginBottom: 4 }}>WOHER ES KOMMT</div>
          <Row label="Laufende Erträge" sub="aus deinen Positionen unten" value={tracked} />
          <Row label="Edgar" sub="verkaufte Trades diesen Monat" value={edgar} />
          <Row label="Waldemar" sub="diesen Monat" value={wal} />
          {active.map(x => <Row key={x.id} label={x.label} sub={x.recurring ? 'jeden Monat' : 'nur diesen Monat'} value={Number(x.amount_eur)} onDelete={async () => { await supabase.from('cash_flow').delete().eq('id', x.id); load() }} />)}
          <div style={{ display: 'grid', gridTemplateColumns: '1.6fr 0.9fr auto', gap: 6, marginTop: 10 }}>
            <input value={f.label} onChange={e => setF({ ...f, label: e.target.value })} placeholder="z. B. Miete Bali, Beratung, Fixkosten" style={inp} />
            <input value={f.amount} onChange={e => setF({ ...f, amount: e.target.value })} onKeyDown={e => { if (e.key === 'Enter') addFlow() }} placeholder="€ pro Monat" inputMode="decimal" style={inp} />
            <button onClick={addFlow} style={{ padding: '0 14px', border: 'none', borderRadius: 4, background: GOLD, color: '#062a1c', fontFamily: MONO, fontWeight: 700, cursor: 'pointer' }}>+</button>
          </div>
          <div style={{ display: 'flex', gap: 14, marginTop: 8, fontSize: 12, color: DIM }}>
            <label style={{ cursor: 'pointer' }}><input type="checkbox" checked={f.expense} onChange={e => setF({ ...f, expense: e.target.checked })} /> Ausgabe</label>
            <label style={{ cursor: 'pointer' }}><input type="checkbox" checked={f.recurring} onChange={e => setF({ ...f, recurring: e.target.checked })} /> jeden Monat</label>
          </div>
          <div style={{ fontSize: 11, color: DIM, marginTop: 10, lineHeight: 1.5 }}>Bot-Ergebnisse schwanken von Monat zu Monat und können negativ sein. Sie sind kein festes Einkommen.</div>
        </div>

        <div>
          <div style={{ fontFamily: MONO, fontSize: 9, letterSpacing: 2, color: DIM, marginBottom: 4 }}>MEILENSTEINE BIS ZUM 1. MAI 2027</div>
          {milestones.length === 0 && <div style={{ fontSize: 13, color: DIM, fontStyle: 'italic', padding: '8px 0' }}>Noch keine. Zwei oder drei messbare Zwischenziele reichen, z. B. „Edgar-Konto auf 25.000 €“ oder „erster zahlender OREN-Kunde“.</div>}
          {milestones.map(g => {
            const left = g.due ? daysBetween(today, g.due) : null
            return (
              <div key={g.id} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '7px 0', borderBottom: `1px solid ${LINE}`, fontSize: 13, opacity: g.done ? 0.5 : 1 }}>
                <button onClick={async () => { await supabase.from('rtk_goals').update({ done: !g.done }).eq('id', g.id); load() }} style={{ width: 20, height: 20, borderRadius: 4, border: `1.5px solid ${g.done ? EMERALD : LINE2}`, background: g.done ? 'rgba(52,211,153,0.2)' : 'transparent', color: EMERALD, cursor: 'pointer', padding: 0, fontSize: 12, flexShrink: 0 }}>{g.done ? '✓' : ''}</button>
                <span style={{ flex: 1, color: TEXT, textDecoration: g.done ? 'line-through' : 'none' }}>{g.title}</span>
                {g.due && <span style={{ fontFamily: MONO, fontSize: 10, color: !g.done && left != null && left < 0 ? RED : DIM }}>{fmtDay(g.due, { day: '2-digit', month: '2-digit', year: '2-digit' })}{!g.done && left != null ? ` · ${left < 0 ? `${-left} T drüber` : `${left} T`}` : ''}</span>}
                <button onClick={async () => { await supabase.from('rtk_goals').delete().eq('id', g.id); load() }} style={{ border: 'none', background: 'none', color: DIM, cursor: 'pointer', fontSize: 14, width: 18 }}>×</button>
              </div>
            )
          })}
          <div style={{ display: 'grid', gridTemplateColumns: '1.6fr 1fr auto', gap: 6, marginTop: 10 }}>
            <input value={m.title} onChange={e => setM({ ...m, title: e.target.value })} onKeyDown={e => { if (e.key === 'Enter') addMilestone() }} placeholder="Meilenstein" style={inp} />
            <input type="date" value={m.due} onChange={e => setM({ ...m, due: e.target.value })} style={inp} />
            <button onClick={addMilestone} style={{ padding: '0 14px', border: 'none', borderRadius: 4, background: GOLD, color: '#062a1c', fontFamily: MONO, fontWeight: 700, cursor: 'pointer' }}>+</button>
          </div>
        </div>
      </div>
    </div>
  )
}
