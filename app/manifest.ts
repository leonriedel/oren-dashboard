import type { MetadataRoute } from 'next'

// Lets OREN be installed as its own app (Dock / home screen) with the RTK look.
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: 'OREN 5.0 RTK',
    short_name: 'OREN',
    description: 'Road to Kingdom',
    start_url: '/dashboard',
    display: 'standalone',
    background_color: '#031a11',
    theme_color: '#031a11',
    icons: [
      { src: '/icon-192.png', sizes: '192x192', type: 'image/png' },
      { src: '/icon-512.png', sizes: '512x512', type: 'image/png' },
      { src: '/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
    ],
  }
}
