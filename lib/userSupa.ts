import { createClient } from '@supabase/supabase-js'

/** Supabase client that reads with the signed-in user's own token (RLS policies decide what they may see).
 *  Independent of which server key Vercel has configured. */
export function userSupa(req: Request) {
  const token = (req.headers.get('authorization') || '').replace(/^Bearer /, '')
  return createClient(process.env.NEXT_PUBLIC_SUPABASE_URL!, process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!, {
    global: { headers: { Authorization: `Bearer ${token}` } },
    auth: { persistSession: false, autoRefreshToken: false },
  })
}
