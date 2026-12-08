import type { Metadata } from 'next'
import './globals.css'
import OrenVoice from '@/components/OrenVoice'

export const metadata: Metadata = {
  title: 'OREN 5.0 RTK — Road to Kingdom',
  description: 'riedel.ai',
  appleWebApp: { capable: true, title: 'OREN', statusBarStyle: 'black-translucent' },
}

export const viewport = { themeColor: '#031a11' }

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="de">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="" />
        <link href="https://fonts.googleapis.com/css2?family=Space+Mono:wght@400;700&family=DM+Sans:opsz,wght@9..40,300;9..40,400;9..40,500;9..40,600&display=swap" rel="stylesheet" />
      </head>
      <body>{children}<OrenVoice /></body>
    </html>
  )
}
