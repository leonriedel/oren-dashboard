'use client'
import { useCallback, useEffect, useMemo, useState } from 'react'
import type { User } from '@supabase/supabase-js'
import { createClient } from '@/lib/supabase'
import { CATEGORIES, DEADLINE_COLS, REPEATS, addDays, completeDeadline, daysBetween, eur, fmtDay, iso, syncDeadlinesToPlan, type Deadline } from '@/lib/plan'

const GOLD = '#f1d78e', DIM = 'rgba(241,215,142,0.55)', TEXT = '#f4dfa4', LINE = 'rgba(236,199,99,0.14)', LINE2 = 'rgba(236,199,99,0.28)'
const PANEL = 'rgba(12,69,46,0.45)', MONO = 'Space Mono, monospace', RED = '#f87171', AMBER = '#fbbf24', EMERALD = '#34d399'
const inp: React.CSSProperties = { background: 'rgba(0,0,0,0.28)', border: `1px solid ${LINE2}`, borderRadius: 6, color: TEXT, padding: '10px 11px', fontSize: 14, outline: 'none', minWidth: 0, fontFamily: 'inherit' }

export default function Deadlines({ user, isMobile }: { user: User; isMobile: boolean }) {
  const supabase = useMemo(() => createClient(), [])
  const today = iso(new Date())
  const [rows, setRows] = useState<Deadline[]>([])
  const [done, setDone] = useState<Deadline[]>([])
  const [needsSql, setNeedsSql] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const [f, setF] = useState({ title: '', due: addDays(today, 14), amount: '', category: 'rechnung', repeat: 'none' as Deadline['repeat'], lead_days: 3 })

  const load = useCallback(async () => {
    const [a, b] = await Promise.all([
      supabase.from('deadlines').select(DEADLINE_COLS).eq('user_id', user.id).eq('done', false).order('due'),
      supabase.from('deadlines').select(DEADLINE_COLS).eq('user_id', user.id).eq('done', true).order('done_at', { ascending: false }).limit(8),
    ])
    if (a.error) { setNeedsSql(/relation|does not exist|schema cache/i.test(a.error.message)); setLoaded(true); return }
    setNeedsSql(false); setRows((a.data || []) as Deadline[]); setDone((b.data || []) as Deadline[]); setLoaded(true)
  }, [supabase, user.id])
  useEffect(() => { load() }, [load])

  async function add() {
    const title = f.title.trim()
    if (!title || !f.due) return
    const amount = f.amount.trim() ? Number(f.amount.replace(/\./g, '').replace(',', '.')) : null
    await supabase.from('deadlines').insert({ user_id: user.id, title, due: f.due, amount: amount != null && isFinite(amount) ? amount : null, category: f.category, repeat: f.repeat, lead_days: f.lead_days })
    setF({ ...f, title: '', amount: '' })
    if (await syncDeadlinesToPlan(supabase, user.id, today)) window.dispatchEvent(new CustomEvent('oren:plan-changed'))
    load()
  }
  async function finish(d: Deadline) {
    setRows(r => r.filter(x => x.id !== d.id))
    await completeDeadline(supabase, user.id, d)
    if (d.plan_task_id) { await supabase.from('plan_tasks').update({ done: true, done_at: new Date().toISOString() }).eq('id', d.plan_task_id); window.dispatchEvent(new CustomEvent('oren:plan-changed')) }
    load()
  }
  async function remove(d: Deadline) { setRows(r => r.filter(x => x.id !== d.id)); await supabase.from('deadlines').delete().eq('id', d.id) }

  const sumOpen = rows.reduce((s, d) => s + (Number(d.amount) || 0), 0)
  const overdue = rows.filter(d => d.due < today), week = rows.filter(d => d.due >= today && daysBetween(today, d.due) <= 7), later = rows.filter(d => daysBetween(today, d.due) > 7)

  const Row = (d: Deadline) => {
    const left = daysBetween(today, d.due)
    const c = left < 0 ? RED : left <= 3 ? AMBER : DIM
    return (
      <div key={d.id} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: isMobile ? '11px 12px' : '11px 16px', borderBottom: `1px solid ${LINE}` }}>
        <button onClick={() => finish(d)} title="erledigt" style={{ width: 22, height: 22, flexShrink: 0, borderRadius: 4, cursor: 'pointer', border: `1.5px solid ${LINE2}`, background: 'transparent', padding: 0 }} />
        <div style={{ width: 74, flexShrink: 0, fontFamily: MONO }}>
          <div style={{ fontSize: 12, color: TEXT }}>{fmtDay(d.due, { day: '2-digit', month: '2-digit', year: '2-digit' })}</div>
          <div style={{ fontSize: 9, color: c, marginTop: 2 }}>{left < 0 ? `${-left} T überfällig` : left === 0 ? 'heute' : left === 1 ? 'morgen' : `in ${left} T`}</div>
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: 15, color: TEXT, wordBreak: 'break-word' }}>{d.title}</div>
          <div style={{ fontFamily: MONO, fontSize: 9, color: DIM, marginTop: 3, letterSpacing: 1 }}>
            {d.category.toUpperCase()}{d.repeat !== 'none' ? ` · ${REPEATS[d.repeat].toUpperCase()}` : ''}{d.planned_day ? ' · IM PLAN' : ` · KOMMT ${d.lead_days} T VORHER IN DEN PLAN`}
          </div>
        </div>
        {d.amount != null && <div style={{ fontFamily: MONO, fontSize: 13, color: GOLD, flexShrink: 0 }}>{eur(Number(d.amount), 2)}</div>}
        <button onClick={() => remove(d)} title="löschen" style={{ width: 28, height: 28, border: 'none', background: 'transparent', color: DIM, cursor: 'pointer', fontSize: 15, flexShrink: 0 }}>×</button>
      </div>
    )
  }
  const Block = ({ title, items, accent }: { title: string; items: Deadline[]; accent: string }) => items.length === 0 ? null : (
    <div style={{ marginBottom: 20, border: `1px solid ${LINE}`, borderLeft: `3px solid ${accent}`, borderRadius: 6, background: PANEL, overflow: 'hidden' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', padding: '11px 16px', borderBottom: `1px solid ${LINE}`, fontFamily: MONO, fontSize: 11, letterSpacing: 3, color: GOLD, fontWeight: 700 }}>
        <span>{title}</span><span style={{ fontSize: 10, color: DIM, fontWeight: 400 }}>{items.length}</span>
      </div>
      {items.map(Row)}
    </div>
  )

  return (
    <div>
      {needsSql && <div style={{ padding: 16, border: `1px solid ${LINE2}`, borderRadius: 6, background: PANEL, color: TEXT, marginBottom: 20, fontSize: 14 }}>Das Fristen-Register braucht noch seine Tabellen. Führe einmal <code>lib/sql/rtk.sql</code> im Supabase SQL Editor aus und lade die Seite neu.</div>}

      <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr 1fr' : '2.2fr 1.1fr 0.9fr 1.1fr 1.2fr auto', gap: 8, marginBottom: 8 }}>
        <input value={f.title} onChange={e => setF({ ...f, title: e.target.value })} onKeyDown={e => { if (e.key === 'Enter') add() }} placeholder="Was ist fällig? z. B. Umsatzsteuer Q4" style={{ ...inp, gridColumn: isMobile ? '1 / -1' : undefined }} />
        <input type="date" value={f.due} onChange={e => setF({ ...f, due: e.target.value })} style={inp} />
        <input value={f.amount} onChange={e => setF({ ...f, amount: e.target.value })} placeholder="Betrag €" inputMode="decimal" style={inp} />
        <select value={f.category} onChange={e => setF({ ...f, category: e.target.value })} style={inp}>{CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}</select>
        <select value={f.repeat} onChange={e => setF({ ...f, repeat: e.target.value as Deadline['repeat'] })} style={inp}>{(Object.keys(REPEATS) as Deadline['repeat'][]).map(r => <option key={r} value={r}>{REPEATS[r]}</option>)}</select>
        <button onClick={add} style={{ padding: '0 18px', minHeight: 40, borderRadius: 6, border: 'none', background: GOLD, color: '#062a1c', fontFamily: MONO, fontWeight: 700, fontSize: 12, letterSpacing: 2, cursor: 'pointer' }}>+</button>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 22, fontFamily: MONO, fontSize: 10, color: DIM, letterSpacing: 1, flexWrap: 'wrap' }}>
        <span>IN DEN PLAN</span>
        {[1, 3, 7, 14].map(n => <button key={n} onClick={() => setF({ ...f, lead_days: n })} style={{ padding: '4px 9px', borderRadius: 4, cursor: 'pointer', fontFamily: MONO, fontSize: 10, border: `1px solid ${f.lead_days === n ? GOLD : LINE2}`, background: f.lead_days === n ? 'rgba(241,215,142,0.18)' : 'transparent', color: f.lead_days === n ? GOLD : DIM }}>{n} T VORHER</button>)}
        <span style={{ marginLeft: 'auto' }}>{rows.length} OFFEN{sumOpen ? ` · ${eur(sumOpen, 2)}` : ''}</span>
      </div>

      <Block title="ÜBERFÄLLIG" items={overdue} accent={RED} />
      <Block title="DIESE WOCHE" items={week} accent={AMBER} />
      <Block title="SPÄTER" items={later} accent={LINE2} />
      {loaded && !needsSql && rows.length === 0 && <div style={{ padding: '26px 16px', fontSize: 14, color: DIM, fontStyle: 'italic', textAlign: 'center' }}>Keine offenen Fristen. Trag oben ein, was nicht vergessen werden darf: Steuertermine, Rechnungen, Versicherungen, Verträge.</div>}

      {done.length > 0 && (
        <div style={{ marginTop: 26 }}>
          <div style={{ fontFamily: MONO, fontSize: 10, letterSpacing: 3, color: DIM, marginBottom: 8 }}>ZULETZT ERLEDIGT</div>
          {done.map(d => <div key={d.id} style={{ display: 'flex', gap: 12, padding: '6px 0', fontSize: 13, color: DIM, borderBottom: `1px solid ${LINE}` }}><span style={{ color: EMERALD }}>✓</span><span style={{ fontFamily: MONO, fontSize: 11, width: 60 }}>{fmtDay(d.due)}</span><span style={{ flex: 1, textDecoration: 'line-through' }}>{d.title}</span>{d.amount != null && <span style={{ fontFamily: MONO, fontSize: 11 }}>{eur(Number(d.amount), 2)}</span>}</div>)}
        </div>
      )}
    </div>
  )
}
