import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { api, setUnauthorizedHandler } from '../api/client'
import { tokenStore } from './tokenStore'

interface AuthState {
  isAuthenticated: boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => tokenStore.get())

  const logout = useCallback(() => {
    tokenStore.clear()
    setToken(null)
  }, [])

  const login = useCallback(async (username: string, password: string) => {
    const { token } = await api.login(username, password)
    tokenStore.set(token)
    setToken(token)
  }, [])

  // Any 401 from the API signs the user out and sends them to /login.
  useEffect(() => setUnauthorizedHandler(logout), [logout])

  const value = useMemo(
    () => ({ isAuthenticated: token !== null, login, logout }),
    [token, login, logout],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
