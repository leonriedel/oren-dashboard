'use client'
import React from 'react'
import HUDBackground from '@/components/HUDBackground'

interface Props {
  onBack: () => void
  icon: string
  title: string
  titleColor: string
  sub: string
  iconBg: string
  children: React.ReactNode
  rightAction?: React.ReactNode
  maxWidth?: number
  calm?: boolean   // no particles / grid behind the content
}

export default function ModuleLayout({ onBack, icon, title, titleColor, sub, iconBg, children, rightAction, maxWidth = 1400, calm = false }: Props) {
  return (
    <>
      {!calm && <HUDBackground />}
      <div style={{
        minHeight: '100vh',
        background: 'radial-gradient(ellipse at center, #073221 0%, #031a11 60%, #000 100%)',
        color: '#f3dea5',
        fontFamily: 'DM Sans, system-ui, sans-serif',
        position: 'relative',
        overflow: 'hidden',
      }}>
        {/* tactical grid */}
        {!calm && <div style={{
          position: 'fixed', inset: 0, pointerEvents: 'none', zIndex: 1, opacity: 0.4,
          backgroundImage: `linear-gradient(rgba(236,199,99,0.035) 1px, transparent 1px), linear-gradient(90deg, rgba(236,199,99,0.035) 1px, transparent 1px)`,
          backgroundSize: '48px 48px',
        }} />}

        {/* HEADER */}
        <div style={{
          position: 'sticky', top: 0, zIndex: 20,
          backdropFilter: 'blur(14px)',
          background: 'linear-gradient(180deg, rgba(1,37,22,0.92) 0%, rgba(1,37,22,0.4) 100%)',
          borderBottom: '1px solid rgba(236,199,99,0.12)',
          padding: '16px clamp(14px, 4vw, 40px)',
        }}>
          <div style={{
            maxWidth, margin: '0 auto',
            display: 'flex', alignItems: 'center', gap: 16,
          }}>
            <button onClick={onBack} style={{
              width: 36, height: 36, borderRadius: 3,
              background: 'rgba(21,119,80,0.55)',
              border: '1px solid rgba(236,199,99,0.28)',
              cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center',
              color: '#f4dfa4', fontSize: 18, flexShrink: 0,
              fontFamily: 'Space Mono, monospace',
            }}>‹</button>

            <div style={{
              width: 42, height: 42, borderRadius: 3,
              background: iconBg,
              border: `1px solid ${titleColor}`,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              fontSize: 18, flexShrink: 0,
              boxShadow: `inset 0 0 12px ${titleColor}40, 0 0 14px ${titleColor}30`,
            }}>{icon}</div>

            <div style={{ flex: 1 }}>
              <div style={{
                fontFamily: 'Space Mono, monospace', fontSize: 15, fontWeight: 700,
                letterSpacing: 3, color: titleColor,
                textShadow: `0 0 20px ${titleColor}50`,
              }}>{title}</div>
              <div style={{
                fontFamily: 'Space Mono, monospace', fontSize: 9.5, letterSpacing: 3,
                color: 'rgba(218,195,132,0.55)', textTransform: 'uppercase', marginTop: 2,
              }}>{sub}</div>
            </div>

            {/* live status indicator */}
            <div className="ml-live" style={{
              display: 'flex', alignItems: 'center', gap: 8,
              padding: '5px 12px',
              background: 'rgba(52,211,153,0.08)',
              border: '1px solid rgba(52,211,153,0.25)',
              borderRadius: 3,
              fontFamily: 'Space Mono, monospace', fontSize: 9, letterSpacing: 2,
              color: '#34d399',
            }}>
              <div style={{ width: 5, height: 5, borderRadius: 50, background: '#34d399', boxShadow: '0 0 8px #34d399' }} />
              <span>LIVE</span>
            </div>

            {rightAction && <div style={{ flexShrink: 0 }}>{rightAction}</div>}
            <style>{`@media (max-width: 520px) { .ml-live { display: none !important } }`}</style>
          </div>
        </div>

        {/* CONTENT */}
        <div style={{
          padding: '28px clamp(14px, 4vw, 40px) 60px',
          maxWidth, margin: '0 auto',
          position: 'relative', zIndex: 5,
        }}>
          {children}
        </div>
      </div>
    </>
  )
}
