import type { SupabaseClient } from '@supabase/supabase-js'

// THE PLAN · shared helpers (browser and server): dates, the deadlines register and its link to the daily plan.

export type Deadline = {
  id: string; title: string; due: string; amount: number | null; category: string; note: string | null
  repeat: 'none' | 'monthly' | 'quarterly' | 'yearly'; lead_days: number; done: boolean; done_at?: string | null
  planned_day: string | null; plan_task_id: string | null
}
export const DEADLINE_COLS = 'id,title,due,amount,category,note,repeat,lead_days,done,done_at,planned_day,plan_task_id'
export const CATEGORIES = ['steuer', 'rechnung', 'versicherung', 'vertrag', 'abo', 'behörde', 'sonstiges'] as const
export const REPEATS: Record<Deadline['repeat'], string> = { none: 'einmalig', monthly: 'monatlich', quarterly: 'vierteljährlich', yearly: 'jährlich' }

export const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const utc = (day: string) => new Date(day + 'T12:00:00Z')
export const addDays = (day: string, n: number) => { const d = utc(day); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10) }
export const daysBetween = (from: string, to: string) => Math.round((utc(to).getTime() - utc(from).getTime()) / 86400000)
export const monday = (day: string) => addDays(day, -((utc(day).getUTCDay() + 6) % 7))
export const fmtDay = (day: string, opts: Intl.DateTimeFormatOptions = { day: '2-digit', month: '2-digit' }) => utc(day).toLocaleDateString('de-DE', { ...opts, timeZone: 'UTC' })
export const eur = (x: number | null | undefined, digits = 0) => x == null ? '' : `${x < 0 ? '−' : ''}€${Math.abs(x).toLocaleString('de-DE', { minimumFractionDigits: digits, maximumFractionDigits: digits })}`

/** Same day next month / quarter / year (clamped to the month's last day). */
export function nextDue(due: string, repeat: Deadline['repeat']): string | null {
  const add = repeat === 'monthly' ? 1 : repeat === 'quarterly' ? 3 : repeat === 'yearly' ? 12 : 0
  if (!add) return null
  const d = utc(due); const dom = d.getUTCDate()
  d.setUTCDate(1); d.setUTCMonth(d.getUTCMonth() + add)
  const last = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate()
  d.setUTCDate(Math.min(dom, last))
  return d.toISOString().slice(0, 10)
}

export const deadlineTaskText = (d: Pick<Deadline, 'title' | 'due' | 'amount'>) =>
  `${d.title} · fällig ${fmtDay(d.due)}${d.amount != null ? ` · ${eur(Number(d.amount), 2)}` : ''}`

/** Puts every open deadline whose lead time has started into today's plan (once). Returns how many were added. */
export async function syncDeadlinesToPlan(supa: SupabaseClient, userId: string, today: string): Promise<number> {
  const { data, error } = await supa.from('deadlines').select(DEADLINE_COLS).eq('user_id', userId).eq('done', false).is('planned_day', null).lte('due', addDays(today, 60))
  if (error || !data?.length) return 0
  let added = 0
  for (const d of data as Deadline[]) {
    if (daysBetween(today, d.due) > d.lead_days) continue
    // claim first, so two open tabs cannot add it twice
    const { data: claimed } = await supa.from('deadlines').update({ planned_day: today }).eq('id', d.id).is('planned_day', null).select('id')
    if (!claimed?.length) continue
    const urgent = daysBetween(today, d.due) <= 1
    const { data: tops } = await supa.from('plan_tasks').select('id').eq('user_id', userId).eq('day', today).eq('top', true)
    const { data: task } = await supa.from('plan_tasks').insert({ user_id: userId, day: today, text: deadlineTaskText(d), top: urgent && (tops?.length || 0) < 3, position: Date.now() / 1000 }).select('id').single()
    if (task) { await supa.from('deadlines').update({ plan_task_id: task.id }).eq('id', d.id); added++ }
  }
  return added
}

/** Marks a deadline done and, if it repeats, creates the next one. */
export async function completeDeadline(supa: SupabaseClient, userId: string, d: Deadline): Promise<void> {
  await supa.from('deadlines').update({ done: true, done_at: new Date().toISOString() }).eq('id', d.id)
  const next = nextDue(d.due, d.repeat)
  if (next) await supa.from('deadlines').insert({ user_id: userId, title: d.title, due: next, amount: d.amount, category: d.category, note: d.note, repeat: d.repeat, lead_days: d.lead_days })
}

/** A plan task was ticked off: if it came from a deadline, complete that deadline too. */
export async function completeDeadlineByTask(supa: SupabaseClient, userId: string, taskId: string): Promise<boolean> {
  const { data } = await supa.from('deadlines').select(DEADLINE_COLS).eq('user_id', userId).eq('plan_task_id', taskId).eq('done', false).limit(1)
  if (!data?.length) return false
  await completeDeadline(supa, userId, data[0] as Deadline)
  return true
}
