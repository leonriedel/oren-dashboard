import { NextResponse } from 'next/server'
import { createClient } from '@supabase/supabase-js'
import { captureNote } from '@/lib/brain/capture'
import { userSupa } from '@/lib/userSupa'
import { completeDeadlineByTask } from '@/lib/plan'

// OREN VOICE · understands a spoken command, answers briefly (to be spoken) and returns actions.
// Data actions (THE PLAN, capture, priority) run here; navigation runs in the browser.
export const runtime = 'nodejs'
export const dynamic = 'force-dynamic'

const SUPA_URL = process.env.NEXT_PUBLIC_SUPABASE_URL!
const SUPA_KEY = process.env.SUPABASE_SERVICE_ROLE_KEY || process.env.SUPABASE_SECRET_KEY!
const ANTHROPIC_KEY = process.env.ANTHROPIC_API_KEY || ''

const TARGETS = ['home', 'plan', 'brain', 'think', 'radar', 'finance', 'news', 'sport', 'estate', 'calendar', 'scalper', 'waldemar']
const TOP_MAX = 3

const isDay = (s: any) => typeof s === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(s)
function addDays(day: string, n: number) {
  const d = new Date(day + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() + n)
  return d.toISOString().slice(0, 10)
}

export async function POST(req: Request) {
  const h = req.headers.get('authorization') || ''
  const token = h.startsWith('Bearer ') ? h.slice(7) : ''
  if (!token) return NextResponse.json({ error: 'forbidden' }, { status: 403 })
  const auth = createClient(SUPA_URL, SUPA_KEY)
  const { data: u } = await auth.auth.getUser(token)
  const supa = userSupa(req)          // all data with Leon's own login (row level security), independent of the server key
  const user = u?.user
  if (!user || (user.app_metadata?.role || user.user_metadata?.role) !== 'admin') return NextResponse.json({ error: 'forbidden' }, { status: 403 })
  if (!ANTHROPIC_KEY) return NextResponse.json({ reply: 'Mir fehlt der Anthropic API Key.', actions: [] })

  const { text, lang, path, history, localTime, localDate } = await req.json().catch(() => ({}))
  const said = String(text || '').trim()
  if (!said) return NextResponse.json({ reply: '', actions: [] })

  const origin = new URL(req.url).origin
  const today = isDay(localDate) ? localDate : new Date().toISOString().slice(0, 10)   // Leon's local day (Bali / Berlin)
  const tomorrow = addDays(today, 1)
  const resolveDay = (d: any) => d === 'tomorrow' ? tomorrow : d === 'today' || !d ? today : isDay(d) ? d : today
  const [plan, prios, cal, mail, notes] = await Promise.all([
    supa.from('plan_tasks').select('id,day,text,done,top,position').eq('user_id', user.id).or(`day.gte.${today},done.eq.false`).order('day').order('position').limit(80),
    supa.from('priorities').select('text,done').eq('user_id', user.id).eq('done', false).order('sort_order').limit(8),
    fetch(`${origin}/api/calendar`, { cache: 'no-store' }).then(r => r.json()).catch(() => ({})),
    fetch(`${origin}/api/mail`, { cache: 'no-store', headers: { authorization: h } }).then(r => r.json()).catch(() => ({})),
    supa.from('brain_notes').select('title,type,project,due,status').eq('user_id', user.id).neq('status', 'archived').order('created_at', { ascending: false }).limit(40),
  ])
  const events = (cal.events || []).filter((e: any) => String(e.date).slice(0, 10) >= today).slice(0, 8).map((e: any) => ({ title: e.title, start: e.date }))
  const mails = (mail.mails || []).slice(0, 5).map((m: any) => ({ from: m.from, subject: m.subject, unread: m.unread }))
  // THE PLAN: every task gets a short ref (t1, t2 …) the model can point at; ids stay on the server
  const tasks: any[] = ((plan as any).data || []).filter((x: any) => x.day <= addDays(today, 7))
  const refs: Record<string, any> = {}
  tasks.forEach((x, i) => { refs[`t${i + 1}`] = x })
  const view = (f: (x: any) => boolean) => Object.entries(refs).filter(([, x]) => f(x)).map(([ref, x]) => ({ ref, text: x.text, top: x.top, done: x.done, ...(x.day !== today && x.day !== tomorrow ? { day: x.day } : {}) }))
  const planCtx = {
    today: view(x => x.day === today),
    tomorrow: view(x => x.day === tomorrow),
    open_from_earlier_days: view(x => x.day < today && !x.done),
    later_this_week: view(x => x.day > tomorrow),
  }

  const prompt = `You are OREN, Leon's personal AI operating system, speaking out loud through his dashboard (like JARVIS). Leon: entrepreneur (OREN, trading bot Edgar, real estate, investments), lives between Bali and Europe.
Local time: ${localTime || 'unknown'}. Current page: ${path || '/dashboard'}. Voice language: ${lang === 'en' ? 'English' : 'German'}.

Leon said: "${said}"

Rules for "reply": it will be SPOKEN. Reply in ${lang === 'en' ? 'English' : 'German'} (if he clearly spoke the other language, use that and set "lang"). Max 2 short sentences, natural, confident, a little dry wit is fine. In German ALWAYS address Leon informally with "du" (du, dir, dein) — never "Sie" or "Ihnen"; you are his close sparring partner, not a butler. No markdown, no lists, no emojis, no URLs. Never read out IDs.

Possible actions (only when he asks for them):
- {"type":"navigate","target": one of ${JSON.stringify(TARGETS)}}  (plan = THE PLAN daily plan, brain = SecondBrain, think = ThinkSpace, estate = Real Estate, scalper = Edgar stock bot, waldemar = Waldemar crypto bot, home = main page)
- THE PLAN is his daily to-do plan (today = ${today}). Anything he wants to DO (task, to-do, call, errand, "remind me to …") goes here:
  {"type":"plan_add","text":"short task text","day":"today"|"tomorrow"|"YYYY-MM-DD","top":true|false}   top = one of the day's Top 3 (max ${TOP_MAX} per day; only when he says top / most important / priority)
  {"type":"plan_done","ref":"t3"}      — he finished it          {"type":"plan_undone","ref":"t3"}
  {"type":"plan_move","ref":"t3","day":"today"|"tomorrow"|"YYYY-MM-DD"}   — e.g. "push it to tomorrow", "bring yesterday's tasks to today" (one action per task)
  {"type":"plan_top","ref":"t3","top":true|false}
  {"type":"plan_delete","ref":"t3"}    — only when he clearly says delete / remove
  {"type":"deadline_add","title":"short title","due":"YYYY-MM-DD","amount":499.8|null,"repeat":"none"|"monthly"|"quarterly"|"yearly"}   — anything with a due date that must not be missed (invoice, reminder/Mahnung, tax, insurance, contract, subscription). It appears in THE PLAN by itself a few days before it is due, so do not also add a plan task for it.
  Use the refs from THE PLAN below; pick the task that best matches his words. If nothing matches or it is ambiguous, do nothing and ask.
  When he asks what is on / what's next / how the day looks: answer from THE PLAN (Top 3 first), no action needed.
- {"type":"capture","text":"..."}  — save a thought/idea/note (NOT a task) to his SecondBrain
- {"type":"stop"} — he says stop / sleep / that's all

CONTEXT
THE PLAN: ${JSON.stringify(planCtx)}
Open priorities: ${JSON.stringify((prios.data || []).map(p => p.text))}
Calendar (upcoming): ${JSON.stringify(events)}
Newest mails: ${JSON.stringify(mails)}
Recent SecondBrain notes: ${JSON.stringify(notes.data || [])}
Recent conversation: ${JSON.stringify((history || []).slice(-6))}

Return ONLY JSON: {"reply":"...","lang":"de"|"en","actions":[...]}`

  try {
    const r = await fetch('https://api.anthropic.com/v1/messages', {
      method: 'POST',
      headers: { 'x-api-key': ANTHROPIC_KEY, 'anthropic-version': '2023-06-01', 'content-type': 'application/json' },
      body: JSON.stringify({ model: 'claude-haiku-4-5', max_tokens: 700, messages: [{ role: 'user', content: prompt }] }),
    })
    const j = await r.json()
    const m = String(j?.content?.[0]?.text || '').match(/\{[\s\S]*\}/)
    const out = m ? JSON.parse(m[0]) : { reply: lang === 'en' ? 'Sorry, I missed that.' : 'Das habe ich nicht verstanden.', actions: [] }
    const actions: any[] = Array.isArray(out.actions) ? out.actions : []
    const clientActions: any[] = []
    let planChanged = false
    const planProblems: string[] = []
    const en = lang === 'en'
    const planAction = async (a: any): Promise<string> => {
      if (a.type === 'plan_add') {
        const text = String(a.text || '').trim().slice(0, 200)
        if (!text) return en ? 'the task had no text' : 'die Aufgabe hatte keinen Text'
        const day = resolveDay(a.day)
        const same = tasks.filter(x => x.day === day)
        const top = !!a.top && same.filter(x => x.top).length < TOP_MAX
        const position = (same.length ? Math.max(...same.map(x => Number(x.position) || 0)) : 0) + 1
        const { data, error } = await supa.from('plan_tasks').insert({ user_id: user.id, day, text, top, position }).select('id,day,text,done,top,position').single()
        if (error) return error.message
        if (data) tasks.push(data)
        return a.top && !top ? (en ? '+Top 3 is already full, so I added it as a normal task' : '+Top 3 ist schon voll, ich habe es als normale Aufgabe eingetragen') : 'ok'
      }
      if (a.type === 'deadline_add') {
        const title = String(a.title || '').trim().slice(0, 160)
        if (!title || !isDay(a.due)) return en ? 'a deadline needs a title and a date' : 'eine Frist braucht einen Titel und ein Datum'
        const amount = a.amount != null && isFinite(Number(a.amount)) ? Number(a.amount) : null
        const repeat = ['monthly', 'quarterly', 'yearly'].includes(a.repeat) ? a.repeat : 'none'
        const { error } = await supa.from('deadlines').insert({ user_id: user.id, title, due: a.due, amount, repeat })
        return error ? (/relation|does not exist|schema cache/i.test(error.message) ? (en ? 'the deadline table is not set up yet' : 'die Fristen-Tabelle ist noch nicht eingerichtet') : error.message) : 'ok'
      }
      const t = refs[String(a.ref || '')]
      if (!t) return en ? 'I could not find that task' : 'ich habe die Aufgabe nicht gefunden'
      let upd: any = null
      if (a.type === 'plan_done') upd = { done: true, done_at: new Date().toISOString() }
      else if (a.type === 'plan_undone') upd = { done: false, done_at: null }
      else if (a.type === 'plan_move') upd = { day: resolveDay(a.day), top: false }
      else if (a.type === 'plan_top') {
        if (a.top && !t.top && tasks.filter(x => x.day === t.day && x.top).length >= TOP_MAX) return en ? 'Top 3 is already full' : 'Top 3 ist schon voll'
        upd = { top: !!a.top }
      }
      else if (a.type === 'plan_delete') {
        const { error } = await supa.from('plan_tasks').delete().eq('id', t.id).eq('user_id', user.id)
        return error ? error.message : 'ok'
      }
      if (!upd) return 'ok'
      const { error } = await supa.from('plan_tasks').update(upd).eq('id', t.id).eq('user_id', user.id)
      if (error) return error.message
      if (a.type === 'plan_done') await completeDeadlineByTask(supa, user.id, t.id).catch(() => false)   // a deadline's task → deadline done, next one scheduled
      Object.assign(t, upd)
      return 'ok'
    }
    for (const a of actions) {
      if (a?.type === 'navigate' && TARGETS.includes(a.target)) clientActions.push({ type: 'navigate', target: a.target })
      else if (a?.type === 'stop') clientActions.push({ type: 'stop' })
      else if (a?.type === 'capture' && a.text) { await captureNote(supa, user.id, String(a.text), { ai: true, today }).catch(() => null); clientActions.push({ type: 'captured' }) }
      else if (typeof a?.type === 'string' && (a.type.startsWith('plan_') || a.type === 'deadline_add')) {
        const res = await planAction(a)
        if (res === 'ok' || res.startsWith('+')) planChanged = true
        if (res !== 'ok') planProblems.push(res.replace(/^\+/, ''))
      }
      else if (a?.type === 'priority' && a.text) { await supa.from('priorities').insert({ user_id: user.id, text: String(a.text).slice(0, 140), done: false, sort_order: 999 }); clientActions.push({ type: 'prioritized' }) }
    }
    if (planChanged) clientActions.push({ type: 'plan_changed' })
    if (planProblems.length) out.reply = `${en ? 'Heads up' : 'Achtung'}: ${planProblems.filter((x, i) => planProblems.indexOf(x) === i).join('; ')}.`
    return NextResponse.json({ reply: String(out.reply || ''), lang: out.lang === 'en' ? 'en' : out.lang === 'de' ? 'de' : (lang || 'de'), actions: clientActions })
  } catch (e) {
    return NextResponse.json({ reply: lang === 'en' ? 'Something went wrong.' : 'Da ist etwas schiefgelaufen.', actions: [], error: String(e) })
  }
}
