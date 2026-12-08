'use client'
import { useCallback, useEffect, useState } from 'react'
import { authFetch } from '@/lib/authFetch'
import { eur, fmtDay, iso } from '@/lib/plan'

const GOLD = '#f1d78e', DIM = 'rgba(241,215,142,0.55)', TEXT = '#f4dfa4', LINE = 'rgba(236,199,99,0.14)', LINE2 = 'rgba(236,199,99,0.3)'
const MONO = 'Space Mono, monospace', RED = '#f87171', AMBER = '#fbbf24', EMERALD = '#34d399'
const KEY = 'oren-briefing-day'

/** Morning briefing. Opens by itself once a day (first visit), or via the BRIEFING button (window event "oren:briefing"). */
export default function Briefing({ isAdmin, onOpenPlan, onNavigate }: { isAdmin: boolean; onOpenPlan: () => void; onNavigate: (path: string) => void }) {
  const [open, setOpen] = useState(false)
  const [d, setD] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const today = iso(new Date())

  const load = useCallback(async () => {
    setErr(null)
    try {
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone
      const r = await authFetch(`/api/briefing?date=${today}&tz=${encodeURIComponent(tz)}`, { cache: 'no-store' })
      const j = await r.json()
      if (j.error) setErr(j.error); else setD(j)
    } catch (e) { setErr(String(e)) }
  }, [today])

  useEffect(() => {
    if (!isAdmin) return
    const show = () => { setOpen(true); load() }
    window.addEventListener('oren:briefing', show)
    let seen: string | null = today
    try { seen = localStorage.getItem(KEY) } catch { /* noop */ }
    if (seen !== today) { try { localStorage.setItem(KEY, today) } catch { /* noop */ } show() }
    return () => window.removeEventListener('oren:briefing', show)
  }, [isAdmin, load, today])

  if (!open || !isAdmin) return null
  const hour = new Date().getHours()
  const hello = hour < 11 ? 'GUTEN MORGEN' : hour < 18 ? 'GUTEN TAG' : 'GUTEN ABEND'
  const close = () => setOpen(false)
  const go = (fn: () => void) => () => { close(); fn() }
  const money = (v: number, cur: string) => `${v >= 0 ? '+' : '−'}${cur}${Math.abs(v).toLocaleString('de-DE', { maximumFractionDigits: 0 })}`

  const Card = ({ title, right, children, accent }: { title: string; right?: React.ReactNode; children: React.ReactNode; accent?: string }) => (
    <div style={{ border: `1px solid ${LINE}`, borderLeft: `3px solid ${accent || LINE2}`, borderRadius: 8, background: 'rgba(12,69,46,0.5)', overflow: 'hidden', minWidth: 0 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '10px 14px', borderBottom: `1px solid ${LINE}` }}>
        <span style={{ fontFamily: MONO, fontSize: 10, letterSpacing: 3, color: GOLD, fontWeight: 700 }}>{title}</span>{right}
      </div>
      <div style={{ padding: '6px 14px 12px' }}>{children}</div>
    </div>
  )
  const line: React.CSSProperties = { display: 'flex', gap: 10, alignItems: 'baseline', padding: '6px 0', fontSize: 14, color: TEXT, borderBottom: `1px solid rgba(236,199,99,0.06)` }
  const none = (t: string) => <div style={{ padding: '8px 0', fontSize: 13, color: DIM, fontStyle: 'italic' }}>{t}</div>
  const link = (label: string, fn: () => void) => <button onClick={go(fn)} style={{ background: 'none', border: 'none', color: DIM, fontFamily: MONO, fontSize: 9, letterSpacing: 1.5, cursor: 'pointer', padding: 0 }}>{label} →</button>

  return (
    <div onClick={close} style={{ position: 'fixed', inset: 0, zIndex: 150, background: 'rgba(0,10,6,0.82)', backdropFilter: 'blur(8px)', overflowY: 'auto', padding: 'clamp(12px, 4vw, 40px)' }}>
      <div onClick={e => e.stopPropagation()} style={{ maxWidth: 980, margin: '0 auto', background: 'linear-gradient(180deg, #073221, #031a11)', border: `1px solid ${LINE2}`, borderRadius: 14, padding: 'clamp(16px, 3vw, 28px)', boxShadow: '0 30px 100px rgba(0,0,0,0.6)' }}>
        <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', marginBottom: 18 }}>
          <div>
            <div style={{ fontFamily: MONO, fontSize: 'clamp(18px, 3vw, 26px)', letterSpacing: 5, color: GOLD, fontWeight: 700 }}>{hello}, LEON</div>
            <div style={{ fontSize: 13, color: DIM, marginTop: 5 }}>{new Date().toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long' })}{d ? ` · noch ${d.countdownDays} Tage bis zum 1. Mai` : ''}</div>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            {d?.speech && <button onClick={() => window.dispatchEvent(new CustomEvent('oren:say', { detail: { text: d.speech, lang: 'de' } }))} style={btn(true)}>▶ VORLESEN</button>}
            <button onClick={close} style={btn(false)}>SCHLIESSEN</button>
          </div>
        </div>

        {err && <div style={{ color: RED, fontSize: 13, marginBottom: 12 }}>Briefing konnte nicht geladen werden: {err}</div>}
        {!d && !err && <div style={{ color: DIM, fontSize: 14, padding: '30px 0', textAlign: 'center' }}>OREN sammelt deinen Tag …</div>}

        {d && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(290px, 1fr))', gap: 12 }}>
            <Card title={`HEUTE · ${d.plan.open.length} OFFEN`} accent={GOLD} right={link('THE PLAN', onOpenPlan)}>
              {d.plan.needsSql ? none('THE PLAN ist noch nicht eingerichtet.') : d.plan.open.length === 0 ? none(d.plan.total ? 'Alles abgehakt.' : 'Noch nichts geplant. Leg deine Top 3 fest.') :
                d.plan.open.slice(0, 7).map((t: any) => <div key={t.id} style={line}><span style={{ color: t.top ? GOLD : DIM, width: 14 }}>{t.top ? '★' : '·'}</span><span style={{ flex: 1, fontWeight: t.top ? 600 : 400 }}>{t.text}</span></div>)}
              {d.plan.open.length > 7 && <div style={{ fontSize: 12, color: DIM, paddingTop: 6 }}>+ {d.plan.open.length - 7} weitere</div>}
              {d.plan.overdue.length > 0 && <div style={{ fontSize: 12, color: AMBER, paddingTop: 8 }}>{d.plan.overdue.length} von früher offen</div>}
            </Card>

            <Card title="FRISTEN · 14 TAGE" accent={d.deadlines.some((x: any) => x.daysLeft < 0) ? RED : d.deadlines.some((x: any) => x.daysLeft <= 3) ? AMBER : undefined} right={link('REGISTER', onOpenPlan)}>
              {d.deadlinesNeedSql ? none('Fristen-Register ist noch nicht eingerichtet.') : d.deadlines.length === 0 ? none('Nichts fällig.') :
                d.deadlines.slice(0, 6).map((x: any) => (
                  <div key={x.id} style={line}>
                    <span style={{ fontFamily: MONO, fontSize: 10, width: 62, flexShrink: 0, color: x.daysLeft < 0 ? RED : x.daysLeft <= 3 ? AMBER : DIM }}>{x.daysLeft < 0 ? `${-x.daysLeft} T zu spät` : x.daysLeft === 0 ? 'heute' : x.daysLeft === 1 ? 'morgen' : fmtDay(x.due)}</span>
                    <span style={{ flex: 1 }}>{x.title}</span>
                    {x.amount != null && <span style={{ fontFamily: MONO, fontSize: 11, color: GOLD }}>{eur(Number(x.amount))}</span>}
                  </div>
                ))}
            </Card>

            <Card title="TERMINE" right={link('KALENDER', () => onNavigate('/dashboard/calendar'))}>
              {d.events.length === 0 ? none('Heute und morgen keine Termine.') : d.events.slice(0, 6).map((e: any, i: number) => (
                <div key={i} style={line}><span style={{ fontFamily: MONO, fontSize: 10, width: 62, flexShrink: 0, color: e.day === d.date ? GOLD : DIM }}>{e.day === d.date ? (e.time || 'heute') : 'morgen'}</span><span style={{ flex: 1 }}>{e.title}</span></div>
              ))}
            </Card>

            <Card title={`MAILS · ${d.mails.unread} UNGELESEN`}>
              {!d.mails.configured ? none('Mail ist nicht verbunden.') : d.mails.items.length === 0 ? none('Nichts Ungelesenes.') : d.mails.items.map((m: any, i: number) => (
                <div key={i} style={{ ...line, display: 'block' }}><div style={{ fontSize: 12, color: DIM }}>{m.from}</div><div style={{ fontSize: 14 }}>{m.subject}</div></div>
              ))}
            </Card>

            <Card title="EDGAR" accent={d.edgar.available && !d.edgar.alive ? RED : EMERALD} right={link('SEITE', () => onNavigate('/edgar-scalper'))}>
              {!d.edgar.available ? none('Keine Daten.') : <>
                <div style={line}><span style={{ flex: 1 }}>{d.edgar.alive ? 'Läuft' : 'Meldet sich nicht'}</span><span style={{ fontFamily: MONO, fontSize: 12, color: GOLD }}>${Math.round(d.edgar.nav).toLocaleString('de-DE')}</span></div>
                {!d.edgar.alive && d.edgar.lastError && <div style={{ fontSize: 12, color: RED, padding: '4px 0' }}>{String(d.edgar.lastError).slice(0, 120)}</div>}
                <div style={line}><span style={{ flex: 1, color: DIM }}>Hält</span><span>{d.edgar.positions.length ? d.edgar.positions.join(' · ') : 'nichts'}</span></div>
                {d.edgar.newSignals.length > 0 && <div style={line}><span style={{ flex: 1, color: DIM }}>Neue Signale</span><span>{d.edgar.newSignals.map((x: any) => x.symbol).join(' · ')}</span></div>}
                <div style={line}><span style={{ flex: 1, color: DIM }}>Offen / Woche / Monat</span><span style={{ fontFamily: MONO, fontSize: 12 }}>{money(d.edgar.unrealized, '$')} / {money(d.edgar.week, '$')} / {money(d.edgar.month, '$')}</span></div>
              </>}
            </Card>

            <Card title="WALDEMAR" accent={d.waldemar.available && d.waldemar.stale ? AMBER : EMERALD} right={link('SEITE', () => onNavigate('/waldemar'))}>
              {!d.waldemar.available ? none('Keine Daten.') : <>
                <div style={line}><span style={{ flex: 1 }}>{d.waldemar.stale ? 'Kein Update seit über 45 Minuten' : d.waldemar.coins.some((c: any) => c.holding) ? 'Investiert' : 'Wartet in Euro'}</span><span style={{ fontFamily: MONO, fontSize: 12, color: GOLD }}>€{Math.round(d.waldemar.equity).toLocaleString('de-DE')}</span></div>
                {d.waldemar.coins.map((c: any) => <div key={c.pair} style={line}><span style={{ flex: 1, color: DIM }}>{c.pair.split('/')[0]}</span><span style={{ fontSize: 13 }}>{c.gap == null ? '—' : `${c.gap >= 0 ? '+' : '−'}${Math.abs(c.gap * 100).toFixed(0)} % zum 50-Tage-Schnitt`}</span></div>)}
                <div style={line}><span style={{ flex: 1, color: DIM }}>Heute / Monat</span><span style={{ fontFamily: MONO, fontSize: 12 }}>{money(d.waldemar.today, '€')} / {money(d.waldemar.month, '€')}</span></div>
              </>}
            </Card>
          </div>
        )}
      </div>
    </div>
  )
}
const btn = (primary: boolean): React.CSSProperties => ({
  fontFamily: MONO, fontSize: 10, letterSpacing: 2, fontWeight: 700, padding: '9px 14px', borderRadius: 6, cursor: 'pointer',
  border: `1px solid ${primary ? GOLD : LINE2}`, background: primary ? GOLD : 'transparent', color: primary ? '#062a1c' : GOLD,
})
