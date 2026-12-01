import { NextResponse } from 'next/server'
import { adminOnly } from '@/lib/apiAuth'

// OREN VOICE · professional speech. Turns OREN's reply into audio with a cloud voice.
//   ELEVENLABS_API_KEY  (+ optional ELEVENLABS_VOICE_ID, ELEVENLABS_MODEL)  → ElevenLabs
//   OPENAI_API_KEY      (+ optional OPENAI_TTS_VOICE, OPENAI_TTS_MODEL)      → OpenAI
// No key set → 204, and the browser falls back to its built-in voice.
export const runtime = 'nodejs'
export const dynamic = 'force-dynamic'

const ELEVEN_KEY = process.env.ELEVENLABS_API_KEY || ''
const ELEVEN_VOICE = process.env.ELEVENLABS_VOICE_ID || 'onwK4e9ZLuTAKqWW03F9'   // "Daniel" — calm male voice, speaks German and English
const ELEVEN_MODEL = process.env.ELEVENLABS_MODEL || 'eleven_multilingual_v2'
const OPENAI_KEY = process.env.OPENAI_API_KEY || ''
const OPENAI_VOICE = process.env.OPENAI_TTS_VOICE || 'onyx'
const OPENAI_MODEL = process.env.OPENAI_TTS_MODEL || 'tts-1-hd'

export async function POST(req: Request) {
  const denied = await adminOnly(req); if (denied) return denied
  const { text } = await req.json().catch(() => ({}))
  const say = String(text || '').trim().slice(0, 700)
  if (!say || (!ELEVEN_KEY && !OPENAI_KEY)) return new NextResponse(null, { status: 204 })
  try {
    const r = ELEVEN_KEY
      ? await fetch(`https://api.elevenlabs.io/v1/text-to-speech/${ELEVEN_VOICE}?output_format=mp3_44100_128`, {
          method: 'POST',
          headers: { 'xi-api-key': ELEVEN_KEY, 'content-type': 'application/json', accept: 'audio/mpeg' },
          body: JSON.stringify({ text: say, model_id: ELEVEN_MODEL, voice_settings: { stability: 0.5, similarity_boost: 0.8 } }),
        })
      : await fetch('https://api.openai.com/v1/audio/speech', {
          method: 'POST',
          headers: { authorization: `Bearer ${OPENAI_KEY}`, 'content-type': 'application/json' },
          body: JSON.stringify({ model: OPENAI_MODEL, voice: OPENAI_VOICE, input: say, response_format: 'mp3' }),
        })
    if (!r.ok) {
      const detail = (await r.text().catch(() => '')).slice(0, 300)
      return NextResponse.json({ error: `voice provider ${r.status}`, detail }, { status: 502 })
    }
    return new NextResponse(r.body, { status: 200, headers: { 'content-type': 'audio/mpeg', 'cache-control': 'no-store' } })
  } catch (e) {
    return NextResponse.json({ error: String(e) }, { status: 502 })
  }
}
