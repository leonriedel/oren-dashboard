'use client'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { User } from '@supabase/supabase-js'
import { createClient } from '@/lib/supabase'
import ModuleLayout from '@/components/ModuleLayout'
import { useIsMobile } from '@/lib/useIsMobile'
import Deadlines from '@/components/plan/Deadlines'
import WeekReview from '@/components/plan/WeekReview'
import WidgetKey from '@/components/plan/WidgetKey'
import { completeDeadlineByTask, syncDeadlinesToPlan } from '@/lib/plan'

type Task = { id: string; day: string; text: string; done: boolean; top: boolean; position: number; created_at?: string }

const GOLD = '#f1d78e', GOLD_DIM = 'rgba(241,215,142,0.55)', TEXT = '#f4dfa4', LINE = 'rgba(236,199,99,0.14)', LINE2 = 'rgba(236,199,99,0.28)'
const PANEL = 'rgba(12,69,46,0.45)', MONO = 'Space Mono, monospace', EMERALD = '#34d399'
const TOP_MAX = 3

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const addDays = (day: string, n: number) => { const d = new Date(day + 'T12:00:00'); d.setDate(d.getDate() + n); return iso(d) }
const label = (day: string) => new Date(day + 'T12:00:00').toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long' })

type View = 'day' | 'deadlines' | 'week'

export default function ThePlan({ user, onBack, initialView }: { user: User; onBack: () => void; initialView?: View }) {
  const supabase = useMemo(() => createClient(), [])
  const isMobile = useIsMobile()
  const today = iso(new Date())
  const [day, setDay] = useState(today)
  const [view, setView] = useState<View>(initialView || 'day')
  const [tasks, setTasks] = useState<Task[]>([])
  const [overdue, setOverdue] = useState<Task[]>([])
  const [loaded, setLoaded] = useState(false)
  const [needsSql, setNeedsSql] = useState(false)
  const [draft, setDraft] = useState('')
  const [asTop, setAsTop] = useState(false)
  const [editing, setEditing] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const load = useCallback(async () => {
    const [a, b] = await Promise.all([
      supabase.from('plan_tasks').select('id,day,text,done,top,position,created_at').eq('user_id', user.id).eq('day', day).order('position').order('created_at'),
      day === today
        ? supabase.from('plan_tasks').select('id,day,text,done,top,position,created_at').eq('user_id', user.id).lt('day', today).eq('done', false).order('day').order('position')
        : Promise.resolve({ data: [], error: null } as any),
    ])
    if (a.error) { setNeedsSql(/relation|does not exist|schema cache/i.test(a.error.message)); setLoaded(true); return }
    setNeedsSql(false)
    setTasks((a.data || []) as Task[])
    setOverdue(((b as any).data || []) as Task[])
    setLoaded(true)
  }, [supabase, user.id, day, today])

  useEffect(() => { load() }, [load])
  useEffect(() => {           // deadlines whose lead time has started land in today's plan
    syncDeadlinesToPlan(supabase, user.id, today).then(n => { if (n) load() }).catch(() => {})
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  useEffect(() => {           // OREN (voice / typed) changed the plan → reload
    const h = () => load()
    window.addEventListener('oren:plan-changed', h)
    return () => window.removeEventListener('oren:plan-changed', h)
  }, [load])

  const top = tasks.filter(t => t.top)
  const rest = tasks.filter(t => !t.top)
  const doneCount = tasks.filter(t => t.done).length
  const pct = tasks.length ? Math.round(doneCount / tasks.length * 100) : 0
  const topOpen = top.filter(t => !t.done).length

  async function add() {
    let text = draft.trim()
    if (!text) return
    let wantTop = asTop
    if (text.startsWith('!')) { wantTop = true; text = text.slice(1).trim() }
    if (wantTop && top.length >= TOP_MAX) wantTop = false
    const position = (tasks.length ? Math.max(...tasks.map(t => t.position)) : 0) + 1
    setDraft(''); setAsTop(false)
    const { data, error } = await supabase.from('plan_tasks').insert({ user_id: user.id, day, text, top: wantTop, position }).select('id,day,text,done,top,position,created_at').single()
    if (!error && data) setTasks(prev => [...prev, data as Task])
    inputRef.current?.focus()
  }

  async function patch(t: Task, p: Partial<Task>) {
    setTasks(prev => prev.map(x => x.id === t.id ? { ...x, ...p } : x))
    const upd: any = { ...p }
    if ('done' in p) upd.done_at = p.done ? new Date().toISOString() : null
    await supabase.from('plan_tasks').update(upd).eq('id', t.id)
    if (p.done) completeDeadlineByTask(supabase, user.id, t.id).catch(() => {})
  }

  async function remove(t: Task) {
    setTasks(prev => prev.filter(x => x.id !== t.id))
    await supabase.from('plan_tasks').delete().eq('id', t.id)
  }

  async function moveTo(t: Task, target: string) {
    setTasks(prev => prev.filter(x => x.id !== t.id))
    setOverdue(prev => prev.filter(x => x.id !== t.id))
    await supabase.from('plan_tasks').update({ day: target, top: false }).eq('id', t.id)
    if (target === day) load()
  }

  async function pullAllOverdue() {
    const ids = overdue.map(t => t.id)
    if (!ids.length) return
    setOverdue([])
    await supabase.from('plan_tasks').update({ day: today, top: false }).in('id', ids)
    load()
  }

  function toggleTop(t: Task) {
    if (!t.top && top.length >= TOP_MAX) return
    patch(t, { top: !t.top })
  }

  const isToday = day === today
  const dayTitle = isToday ? 'HEUTE' : day === addDays(today, 1) ? 'MORGEN' : day === addDays(today, -1) ? 'GESTERN' : label(day).split(',')[0].toUpperCase()

  const Row = ({ t, idx }: { t: Task; idx?: number }) => (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 12, padding: isMobile ? '12px 12px' : '12px 16px',
      borderBottom: `1px solid ${LINE}`, opacity: t.done ? 0.5 : 1,
    }}>
      <button onClick={() => patch(t, { done: !t.done })} aria-label="erledigt" style={{
        width: 22, height: 22, flexShrink: 0, borderRadius: 4, cursor: 'pointer',
        border: `1.5px solid ${t.done ? EMERALD : t.top ? GOLD : LINE2}`,
        background: t.done ? 'rgba(52,211,153,0.2)' : 'transparent', color: EMERALD, fontSize: 13, lineHeight: '18px', padding: 0,
      }}>{t.done ? '✓' : ''}</button>
      {idx !== undefined && <span style={{ fontFamily: MONO, fontSize: 11, color: GOLD, width: 18 }}>{String(idx).padStart(2, '0')}</span>}
      {editing === t.id ? (
        <input autoFocus defaultValue={t.text}
          onBlur={e => { const v = e.target.value.trim(); setEditing(null); if (v && v !== t.text) patch(t, { text: v }) }}
          onKeyDown={e => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur(); if (e.key === 'Escape') setEditing(null) }}
          style={{ flex: 1, background: 'rgba(0,0,0,0.25)', border: `1px solid ${LINE2}`, borderRadius: 4, color: TEXT, padding: '6px 8px', fontSize: 15 }} />
      ) : (
        <div onClick={() => setEditing(t.id)} style={{
          flex: 1, fontSize: t.top ? 16 : 15, color: TEXT, cursor: 'text', lineHeight: 1.4,
          textDecoration: t.done ? 'line-through' : 'none', fontWeight: t.top ? 600 : 400, wordBreak: 'break-word',
        }}>{t.text}</div>
      )}
      <div style={{ display: 'flex', gap: 4, flexShrink: 0 }}>
        <IconBtn title={t.top ? 'aus Top 3 nehmen' : top.length >= TOP_MAX ? 'Top 3 ist voll' : 'in Top 3'} onClick={() => toggleTop(t)} active={t.top} disabled={!t.top && top.length >= TOP_MAX}>★</IconBtn>
        {!t.done && <IconBtn title="auf morgen schieben" onClick={() => moveTo(t, addDays(day, 1))}>→</IconBtn>}
        <IconBtn title="löschen" onClick={() => remove(t)}>×</IconBtn>
      </div>
    </div>
  )

  return (
    <ModuleLayout onBack={onBack} icon="◆" title="THE PLAN" titleColor={GOLD} sub="Tag · Fristen · Woche" calm maxWidth={860}
      iconBg="linear-gradient(135deg, rgba(236,199,99,0.45), rgba(21,119,80,0.35))">
      <div style={{ maxWidth: 860, margin: '0 auto', padding: isMobile ? '18px 14px 80px' : '28px 0 80px', position: 'relative', zIndex: 2 }}>

        {/* views */}
        <div style={{ display: 'flex', gap: 6, marginBottom: 22 }}>
          {([['day', 'TAG'], ['deadlines', 'FRISTEN'], ['week', 'WOCHE']] as [View, string][]).map(([k, l]) => (
            <button key={k} onClick={() => setView(k)} style={{
              flex: 1, padding: '10px 0', borderRadius: 6, cursor: 'pointer', fontFamily: MONO, fontSize: 11, letterSpacing: 3, fontWeight: 700,
              border: `1px solid ${view === k ? GOLD : LINE2}`, background: view === k ? 'rgba(241,215,142,0.16)' : 'transparent', color: view === k ? GOLD : GOLD_DIM,
            }}>{l}</button>
          ))}
        </div>
        {view === 'deadlines' && <Deadlines user={user} isMobile={isMobile} />}
        {view === 'week' && <WeekReview user={user} isMobile={isMobile} />}
        {view === 'week' && !isMobile && <WidgetKey />}
        {view === 'day' && <>

        {/* day switcher */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 18 }}>
          <NavBtn onClick={() => setDay(addDays(day, -1))}>‹</NavBtn>
          <div style={{ textAlign: 'center', flex: 1 }}>
            <div style={{ fontFamily: MONO, fontSize: isMobile ? 22 : 28, letterSpacing: 6, color: GOLD, fontWeight: 700 }}>{dayTitle}</div>
            <div style={{ fontSize: 13, color: GOLD_DIM, marginTop: 4 }}>{label(day)}</div>
            {!isToday && <button onClick={() => setDay(today)} style={{ marginTop: 8, background: 'none', border: `1px solid ${LINE2}`, color: GOLD, fontFamily: MONO, fontSize: 10, letterSpacing: 2, padding: '4px 10px', borderRadius: 3, cursor: 'pointer' }}>ZU HEUTE</button>}
          </div>
          <NavBtn onClick={() => setDay(addDays(day, 1))}>›</NavBtn>
        </div>

        {/* progress */}
        <div style={{ marginBottom: 22 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontFamily: MONO, fontSize: 10, letterSpacing: 2, color: GOLD_DIM, marginBottom: 6 }}>
            <span>{doneCount} / {tasks.length} ERLEDIGT</span>
            <span>{tasks.length ? `${pct}%` : ''}{top.length > 0 && topOpen === 0 ? ' · TOP 3 GESCHAFFT' : ''}</span>
          </div>
          <div style={{ height: 6, background: 'rgba(0,0,0,0.3)', borderRadius: 3, overflow: 'hidden', border: `1px solid ${LINE}` }}>
            <div style={{ width: `${pct}%`, height: '100%', background: `linear-gradient(90deg, ${EMERALD}, ${GOLD})`, transition: 'width .3s' }} />
          </div>
        </div>

        {needsSql && (
          <div style={{ padding: 16, border: `1px solid ${LINE2}`, borderRadius: 6, background: PANEL, color: TEXT, marginBottom: 20, fontSize: 14 }}>
            THE PLAN braucht noch seine Tabelle. Führe einmal <code>lib/sql/plan.sql</code> im Supabase SQL Editor aus und lade die Seite neu.
          </div>
        )}

        {/* add */}
        <div style={{ display: 'flex', gap: 8, marginBottom: 26 }}>
          <input ref={inputRef} value={draft} onChange={e => setDraft(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') add() }}
            placeholder={isToday ? 'Was steht heute an? (Enter)' : 'Aufgabe für diesen Tag (Enter)'}
            style={{ flex: 1, minWidth: 0, background: 'rgba(0,0,0,0.28)', border: `1px solid ${LINE2}`, borderRadius: 6, color: TEXT, padding: '13px 14px', fontSize: 15, outline: 'none' }} />
          <button onClick={() => setAsTop(v => !v)} title="als Top-3-Aufgabe anlegen" disabled={top.length >= TOP_MAX}
            style={{ padding: '0 14px', borderRadius: 6, cursor: top.length >= TOP_MAX ? 'default' : 'pointer', fontFamily: MONO, fontSize: 11, letterSpacing: 1,
              border: `1px solid ${asTop ? GOLD : LINE2}`, background: asTop ? 'rgba(241,215,142,0.18)' : 'transparent', color: asTop ? GOLD : GOLD_DIM, opacity: top.length >= TOP_MAX ? 0.35 : 1 }}>{isMobile ? '★' : '★ TOP'}</button>
          <button onClick={add} style={{ padding: '0 18px', borderRadius: 6, border: 'none', background: GOLD, color: '#062a1c', fontFamily: MONO, fontWeight: 700, fontSize: 12, letterSpacing: 2, cursor: 'pointer' }}>+</button>
        </div>

        {/* overdue */}
        {isToday && overdue.length > 0 && (
          <Section title="OFFEN VON FRÜHER" right={<SmallBtn onClick={pullAllOverdue}>ALLE AUF HEUTE</SmallBtn>} accent="rgba(251,191,36,0.6)">
            {overdue.map(t => (
              <div key={t.id} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '10px 16px', borderBottom: `1px solid ${LINE}` }}>
                <span style={{ fontFamily: MONO, fontSize: 10, color: 'rgba(251,191,36,0.8)', width: 52, flexShrink: 0 }}>{new Date(t.day + 'T12:00:00').toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit' })}</span>
                <div style={{ flex: 1, fontSize: 14, color: TEXT, opacity: 0.85 }}>{t.text}</div>
                <SmallBtn onClick={() => moveTo(t, today)}>AUF HEUTE</SmallBtn>
                <IconBtn title="löschen" onClick={async () => { setOverdue(p => p.filter(x => x.id !== t.id)); await supabase.from('plan_tasks').delete().eq('id', t.id) }}>×</IconBtn>
              </div>
            ))}
          </Section>
        )}

        {/* top 3 */}
        <Section title="TOP 3 · DAS MUSS HEUTE PASSIEREN" right={<span style={{ fontFamily: MONO, fontSize: 10, color: GOLD_DIM }}>{top.length}/{TOP_MAX}</span>} accent={GOLD} big>
          {top.length === 0
            ? <Empty>{loaded ? 'Markiere bis zu drei Aufgaben mit ★ – das sind die Dinge, die den Tag zum Erfolg machen.' : '…'}</Empty>
            : top.map((t, i) => <div key={t.id}>{Row({ t, idx: i + 1 })}</div>)}
        </Section>

        {/* rest */}
        <Section title="TO-DOS" right={<span style={{ fontFamily: MONO, fontSize: 10, color: GOLD_DIM }}>{rest.filter(t => !t.done).length} OFFEN</span>}>
          {rest.length === 0
            ? <Empty>{loaded ? 'Noch nichts geplant.' : '…'}</Empty>
            : [...rest.filter(t => !t.done), ...rest.filter(t => t.done)].map(t => <div key={t.id}>{Row({ t })}</div>)}
        </Section>

        {!isMobile && <div style={{ fontFamily: MONO, fontSize: 10, letterSpacing: 1.5, color: 'rgba(241,215,142,0.35)', textAlign: 'center', marginTop: 24, lineHeight: 1.8 }}>
          TEXT ANKLICKEN = BEARBEITEN · ★ = TOP 3 · → = AUF MORGEN · „!“ VOR DEM TEXT = DIREKT IN TOP 3
        </div>}
        </>}
      </div>
    </ModuleLayout>
  )
}

function Section({ title, right, children, accent, big }: { title: string; right?: React.ReactNode; children: React.ReactNode; accent?: string; big?: boolean }) {
  return (
    <div style={{ marginBottom: 22, border: `1px solid ${big ? 'rgba(236,199,99,0.35)' : LINE}`, borderLeft: `3px solid ${accent || LINE2}`, borderRadius: 6, background: PANEL, overflow: 'hidden' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '12px 16px', borderBottom: `1px solid ${LINE}` }}>
        <span style={{ fontFamily: MONO, fontSize: 11, letterSpacing: 3, color: GOLD, fontWeight: 700 }}>{title}</span>
        {right}
      </div>
      {children}
    </div>
  )
}
function Empty({ children }: { children: React.ReactNode }) {
  return <div style={{ padding: '18px 16px', fontSize: 13, color: GOLD_DIM, fontStyle: 'italic' }}>{children}</div>
}
function IconBtn({ children, onClick, title, active, disabled }: { children: React.ReactNode; onClick: () => void; title: string; active?: boolean; disabled?: boolean }) {
  return <button onClick={onClick} title={title} disabled={disabled} style={{
    width: 30, height: 30, borderRadius: 4, border: `1px solid ${active ? GOLD : 'transparent'}`, background: active ? 'rgba(241,215,142,0.15)' : 'transparent',
    color: active ? GOLD : GOLD_DIM, cursor: disabled ? 'default' : 'pointer', fontSize: 15, opacity: disabled ? 0.3 : 1, padding: 0,
  }}>{children}</button>
}
function SmallBtn({ children, onClick }: { children: React.ReactNode; onClick: () => void }) {
  return <button onClick={onClick} style={{ background: 'transparent', border: `1px solid ${LINE2}`, color: GOLD, fontFamily: MONO, fontSize: 9, letterSpacing: 1.5, padding: '5px 9px', borderRadius: 3, cursor: 'pointer', whiteSpace: 'nowrap' }}>{children}</button>
}
function NavBtn({ children, onClick }: { children: React.ReactNode; onClick: () => void }) {
  return <button onClick={onClick} style={{ width: 44, height: 44, borderRadius: 6, border: `1px solid ${LINE2}`, background: PANEL, color: GOLD, fontSize: 22, cursor: 'pointer', flexShrink: 0 }}>{children}</button>
}
