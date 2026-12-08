'use client'
import { useCallback, useEffect, useMemo, useState } from 'react'
import type { User } from '@supabase/supabase-js'
import { createClient } from '@/lib/supabase'
import { authFetch } from '@/lib/authFetch'
import { DEADLINE_COLS, addDays, eur, fmtDay, iso, monday, type Deadline } from '@/lib/plan'

type Task = { id: string; day: string; text: string; done: boolean; top: boolean }
const GOLD = '#f1d78e', DIM = 'rgba(241,215,142,0.55)', TEXT = '#f4dfa4', LINE = 'rgba(236,199,99,0.14)', LINE2 = 'rgba(236,199,99,0.28)'
const PANEL = 'rgba(12,69,46,0.45)', MONO = 'Space Mono, monospace', RED = '#f87171', EMERALD = '#34d399'
const DAYS = ['MO', 'DI', 'MI', 'DO', 'FR', 'SA', 'SO']

export default function WeekReview({ user, isMobile }: { user: User; isMobile: boolean }) {
  const supabase = useMemo(() => createClient(), [])
  const today = iso(new Date())
  const [start, setStart] = useState(monday(today))
  const [tasks, setTasks] = useState<Task[]>([])
  const [deadlines, setDeadlines] = useState<Deadline[]>([])
  const [bots, setBots] = useState<{ edgar: number | null; edgarTrades: number; waldemar: number | null }>({ edgar: null, edgarTrades: 0, waldemar: null })
  const [moved, setMoved] = useState<string | null>(null)
  const end = addDays(start, 6), nextMon = addDays(start, 7)
  const isCurrent = start === monday(today)

  const load = useCallback(async () => {
    const [t, d] = await Promise.all([
      supabase.from('plan_tasks').select('id,day,text,done,top').eq('user_id', user.id).gte('day', start).lte('day', end).order('day').order('position'),
      supabase.from('deadlines').select(DEADLINE_COLS).eq('user_id', user.id).lte('due', addDays(end, 7)).order('due'),
    ])
    setTasks((t.data || []) as Task[])
    setDeadlines(((d.data || []) as Deadline[]).filter(x => !x.done || (x.done_at || '').slice(0, 10) >= start))
    const [e, w] = await Promise.all([
      authFetch('/api/edgar/scalper/periods').then(r => r.json()).catch(() => null),
      authFetch('/api/waldemar').then(r => r.json()).catch(() => null),
    ])
    const ew = e?.available ? (e.weeks || []).find((x: any) => x.key === start) : null
    const wd = w?.available ? (w.daily || []).filter((x: any) => x.day >= start && x.day <= end) : null
    setBots({ edgar: e?.available ? (ew?.pnl || 0) : null, edgarTrades: ew?.trades || 0, waldemar: wd ? wd.reduce((s: number, x: any) => s + (x.pnl || 0), 0) : null })
  }, [supabase, user.id, start, end])
  useEffect(() => { setMoved(null); load() }, [load])

  const done = tasks.filter(t => t.done), open = tasks.filter(t => !t.done)
  const tops = tasks.filter(t => t.top)
  const pct = tasks.length ? Math.round(done.length / tasks.length * 100) : 0
  const dlDone = deadlines.filter(d => d.done), dlMissed = deadlines.filter(d => !d.done && d.due <= end && d.due < today), dlNext = deadlines.filter(d => !d.done && d.due > end)
  // proposal for next week's Top 3: unfinished Top tasks first, then deadlines due next week, then the oldest open tasks
  const proposal = [
    ...open.filter(t => t.top).map(t => t.text),
    ...dlNext.map(d => `${d.title} (fällig ${fmtDay(d.due)})`),
    ...open.filter(t => !t.top).map(t => t.text),
  ].filter((x, i, a) => a.indexOf(x) === i).slice(0, 3)

  async function carryOver() {
    const target = isCurrent || nextMon <= today ? (nextMon > today ? nextMon : today) : nextMon
    const ids = open.map(t => t.id)
    if (!ids.length) return
    await supabase.from('plan_tasks').update({ day: target, top: false }).in('id', ids)
    setMoved(`${ids.length} Aufgaben auf ${fmtDay(target, { weekday: 'long', day: '2-digit', month: '2-digit' })} geschoben`)
    window.dispatchEvent(new CustomEvent('oren:plan-changed'))
    load()
  }

  const Tile = ({ label, value, sub, color }: { label: string; value: string; sub?: string; color?: string }) => (
    <div style={{ padding: '12px 14px', border: `1px solid ${LINE}`, borderRadius: 6, background: PANEL, minWidth: 0 }}>
      <div style={{ fontFamily: MONO, fontSize: 9, letterSpacing: 2, color: DIM }}>{label}</div>
      <div style={{ fontFamily: MONO, fontSize: 20, fontWeight: 700, color: color || GOLD, marginTop: 4 }}>{value}</div>
      {sub && <div style={{ fontSize: 11, color: DIM, marginTop: 2 }}>{sub}</div>}
    </div>
  )
  const money = (v: number | null, cur: string) => v == null ? '—' : `${v >= 0 ? '+' : '−'}${cur}${Math.abs(v).toLocaleString('de-DE', { maximumFractionDigits: 0 })}`
  const Section = ({ title, children, right }: { title: string; children: React.ReactNode; right?: React.ReactNode }) => (
    <div style={{ marginBottom: 20, border: `1px solid ${LINE}`, borderRadius: 6, background: PANEL, overflow: 'hidden' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '11px 16px', borderBottom: `1px solid ${LINE}` }}>
        <span style={{ fontFamily: MONO, fontSize: 11, letterSpacing: 3, color: GOLD, fontWeight: 700 }}>{title}</span>{right}
      </div>
      {children}
    </div>
  )
  const empty = (t: string) => <div style={{ padding: '14px 16px', fontSize: 13, color: DIM, fontStyle: 'italic' }}>{t}</div>

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 18 }}>
        <button onClick={() => setStart(addDays(start, -7))} style={nav}>‹</button>
        <div style={{ textAlign: 'center' }}>
          <div style={{ fontFamily: MONO, fontSize: isMobile ? 18 : 24, letterSpacing: 5, color: GOLD, fontWeight: 700 }}>{isCurrent ? 'DIESE WOCHE' : start === addDays(monday(today), -7) ? 'LETZTE WOCHE' : 'WOCHE'}</div>
          <div style={{ fontSize: 13, color: DIM, marginTop: 4 }}>{fmtDay(start)} – {fmtDay(end, { day: '2-digit', month: '2-digit', year: 'numeric' })}</div>
        </div>
        <button onClick={() => setStart(addDays(start, 7))} style={nav}>›</button>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr 1fr' : 'repeat(4, 1fr)', gap: 10, marginBottom: 14 }}>
        <Tile label="ERLEDIGT" value={`${done.length} / ${tasks.length}`} sub={tasks.length ? `${pct} %` : 'nichts geplant'} color={pct >= 80 ? EMERALD : GOLD} />
        <Tile label="TOP 3 GESCHAFFT" value={`${tops.filter(t => t.done).length} / ${tops.length}`} />
        <Tile label="EDGAR" value={money(bots.edgar, '$')} sub={bots.edgar == null ? '' : `${bots.edgarTrades} Trades verkauft`} color={(bots.edgar || 0) < 0 ? RED : (bots.edgar || 0) > 0 ? EMERALD : GOLD} />
        <Tile label="WALDEMAR" value={money(bots.waldemar, '€')} color={(bots.waldemar || 0) < 0 ? RED : (bots.waldemar || 0) > 0 ? EMERALD : GOLD} />
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', gap: 6, marginBottom: 20 }}>
        {DAYS.map((n, i) => {
          const day = addDays(start, i), ts = tasks.filter(t => t.day === day), dn = ts.filter(t => t.done).length
          return (
            <div key={n} style={{ padding: '8px 4px', textAlign: 'center', border: `1px solid ${day === today ? GOLD : LINE}`, borderRadius: 6, background: PANEL }}>
              <div style={{ fontFamily: MONO, fontSize: 9, color: DIM, letterSpacing: 1 }}>{n}</div>
              <div style={{ fontFamily: MONO, fontSize: 13, color: ts.length && dn === ts.length ? EMERALD : TEXT, marginTop: 3 }}>{ts.length ? `${dn}/${ts.length}` : '·'}</div>
            </div>
          )
        })}
      </div>

      <Section title="VORSCHLAG TOP 3 FÜR DIE NÄCHSTE WOCHE">
        {proposal.length === 0 ? empty('Nichts offen. Leg die drei wichtigsten Dinge der neuen Woche selbst fest.') : proposal.map((p, i) => (
          <div key={i} style={{ display: 'flex', gap: 12, padding: '10px 16px', borderBottom: `1px solid ${LINE}`, fontSize: 15, color: TEXT }}><span style={{ fontFamily: MONO, color: GOLD, fontSize: 11, paddingTop: 3 }}>0{i + 1}</span>{p}</div>
        ))}
      </Section>

      <Section title={`LIEGEN GEBLIEBEN · ${open.length}`} right={open.length > 0 ? <button onClick={carryOver} style={small}>ALLE AUF {isCurrent && nextMon > today ? 'MONTAG' : 'HEUTE'}</button> : undefined}>
        {moved && <div style={{ padding: '10px 16px', fontSize: 13, color: EMERALD }}>{moved}</div>}
        {open.length === 0 ? empty(tasks.length ? 'Alles erledigt.' : 'In dieser Woche war nichts geplant.') : open.map(t => (
          <div key={t.id} style={{ display: 'flex', gap: 12, padding: '9px 16px', borderBottom: `1px solid ${LINE}`, fontSize: 14, color: TEXT }}><span style={{ fontFamily: MONO, fontSize: 10, color: DIM, width: 44, flexShrink: 0, paddingTop: 2 }}>{fmtDay(t.day)}</span><span style={{ flex: 1 }}>{t.top ? '★ ' : ''}{t.text}</span></div>
        ))}
      </Section>

      <Section title="FRISTEN">
        {dlDone.length + dlMissed.length + dlNext.length === 0 ? empty('Keine Fristen in diesem Zeitraum.') : <>
          {dlMissed.map(d => <div key={d.id} style={row}><span style={{ color: RED, fontFamily: MONO, fontSize: 10, width: 86 }}>VERPASST</span><span style={{ flex: 1 }}>{d.title}</span><span style={{ fontFamily: MONO, fontSize: 11, color: DIM }}>{fmtDay(d.due)}{d.amount != null ? ` · ${eur(Number(d.amount), 2)}` : ''}</span></div>)}
          {dlDone.map(d => <div key={d.id} style={row}><span style={{ color: EMERALD, fontFamily: MONO, fontSize: 10, width: 86 }}>ERLEDIGT</span><span style={{ flex: 1 }}>{d.title}</span><span style={{ fontFamily: MONO, fontSize: 11, color: DIM }}>{d.amount != null ? eur(Number(d.amount), 2) : ''}</span></div>)}
          {dlNext.map(d => <div key={d.id} style={row}><span style={{ color: GOLD, fontFamily: MONO, fontSize: 10, width: 86 }}>KOMMT</span><span style={{ flex: 1 }}>{d.title}</span><span style={{ fontFamily: MONO, fontSize: 11, color: DIM }}>{fmtDay(d.due)}{d.amount != null ? ` · ${eur(Number(d.amount), 2)}` : ''}</span></div>)}
        </>}
      </Section>

      <Section title={`ERLEDIGT · ${done.length}`}>
        {done.length === 0 ? empty('Noch nichts abgehakt.') : done.map(t => (
          <div key={t.id} style={{ display: 'flex', gap: 12, padding: '7px 16px', borderBottom: `1px solid ${LINE}`, fontSize: 13, color: DIM }}><span style={{ color: EMERALD }}>✓</span><span style={{ fontFamily: MONO, fontSize: 10, width: 40, flexShrink: 0, paddingTop: 2 }}>{fmtDay(t.day)}</span><span style={{ flex: 1 }}>{t.text}</span></div>
        ))}
      </Section>
    </div>
  )
}
const nav: React.CSSProperties = { width: 44, height: 44, borderRadius: 6, border: `1px solid ${LINE2}`, background: PANEL, color: GOLD, fontSize: 22, cursor: 'pointer', flexShrink: 0 }
const small: React.CSSProperties = { background: 'transparent', border: `1px solid ${LINE2}`, color: GOLD, fontFamily: MONO, fontSize: 9, letterSpacing: 1.5, padding: '5px 9px', borderRadius: 3, cursor: 'pointer', whiteSpace: 'nowrap' }
const row: React.CSSProperties = { display: 'flex', gap: 12, alignItems: 'baseline', padding: '9px 16px', borderBottom: `1px solid ${LINE}`, fontSize: 14, color: TEXT }
