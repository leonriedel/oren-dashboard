'use client'
import { useMemo, useState } from 'react'
import { createClient } from '@/lib/supabase'

const GOLD = '#f1d78e', DIM = 'rgba(203,185,136,0.6)', TEXT = '#f4dfa4', LINE2 = 'rgba(236,199,99,0.3)', MONO = 'Space Mono, monospace'

/** Creates the secret key for the Mac desktop widget. Shown once; a new key replaces the old one. */
export default function WidgetKey() {
  const supabase = useMemo(() => createClient(), [])
  const [open, setOpen] = useState(false)
  const [key, setKey] = useState('')
  const [msg, setMsg] = useState('')
  const [copied, setCopied] = useState(false)

  async function create() {
    setMsg(''); setCopied(false)
    const { data, error } = await supabase.rpc('create_widget_token')
    if (error || !data) { setMsg(/function|schema cache/i.test(error?.message || '') ? 'Führe zuerst einmal lib/sql/widget.sql im Supabase SQL Editor aus.' : (error?.message || 'Hat nicht geklappt.')); return }
    setKey(String(data))
  }
  const btn: React.CSSProperties = { padding: '8px 14px', borderRadius: 4, border: `1px solid ${LINE2}`, background: 'transparent', color: GOLD, fontFamily: MONO, fontSize: 10, letterSpacing: 2, fontWeight: 700, cursor: 'pointer' }

  if (!open) return <div style={{ textAlign: 'center', marginTop: 34 }}><button onClick={() => setOpen(true)} style={{ ...btn, border: 'none', color: DIM }}>MAC-WIDGET VERBINDEN</button></div>
  return (
    <div style={{ marginTop: 34, padding: '16px 18px', border: `1px solid ${LINE2}`, borderRadius: 6, background: 'rgba(0,0,0,0.2)' }}>
      <div style={{ fontFamily: MONO, fontSize: 10, letterSpacing: 3, color: GOLD, fontWeight: 700, marginBottom: 8 }}>MAC-WIDGET</div>
      <div style={{ fontSize: 13, color: TEXT, lineHeight: 1.6, marginBottom: 12 }}>
        Der Schlüssel erlaubt dem Widget, deinen Plan zu lesen – mehr nicht. Er wird nur dieses eine Mal angezeigt. Ein neuer Schlüssel macht den alten ungültig.
      </div>
      {key
        ? <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <code style={{ flex: 1, minWidth: 220, padding: '8px 10px', background: 'rgba(0,0,0,0.35)', borderRadius: 4, color: TEXT, fontSize: 12, wordBreak: 'break-all' }}>{key}</code>
            <button onClick={async () => { try { await navigator.clipboard.writeText(key); setCopied(true) } catch { setMsg('Kopieren ging nicht – markiere den Schlüssel von Hand.') } }} style={{ ...btn, background: GOLD, color: '#062a1c', border: 'none' }}>{copied ? 'KOPIERT ✓' : 'KOPIEREN'}</button>
          </div>
        : <button onClick={create} style={btn}>SCHLÜSSEL ERZEUGEN</button>}
      {msg && <div style={{ fontSize: 12, color: '#f87171', marginTop: 10 }}>{msg}</div>}
    </div>
  )
}
