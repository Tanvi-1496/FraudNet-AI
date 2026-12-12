import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, tokenStore } from './api'

export type Role = 'admin' | 'analyst' | 'viewer'
export interface User { id: number; email: string; full_name: string; role: Role }

interface AuthCtx {
  user: User | null
  loading: boolean
  login: (email: string, password: string) => Promise<void>
  logout: () => void
  can: (role: Role) => boolean
}

const Ctx = createContext<AuthCtx | null>(null)
const RANK: Record<Role, number> = { viewer: 0, analyst: 1, admin: 2 }

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(!!tokenStore.get())

  useEffect(() => {
    if (!tokenStore.get()) return
    api.get<User>('/api/auth/me').then(setUser).catch(() => tokenStore.clear()).finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    const h = () => setUser(null)
    window.addEventListener('fraudnet:logout', h)
    return () => window.removeEventListener('fraudnet:logout', h)
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const r = await api.post<{ access_token: string; user: User }>('/api/auth/login', { email, password })
    tokenStore.set(r.access_token)
    setUser(r.user)
  }, [])

  const logout = useCallback(() => {
    tokenStore.clear()
    setUser(null)
  }, [])

  const can = useCallback((role: Role) => !!user && RANK[user.role] >= RANK[role], [user])

  return <Ctx.Provider value={{ user, loading, login, logout, can }}>{children}</Ctx.Provider>
}

export function useAuth() {
  const c = useContext(Ctx)
  if (!c) throw new Error('useAuth outside AuthProvider')
  return c
}
