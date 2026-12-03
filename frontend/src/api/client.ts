import { tokenStore } from '../auth/tokenStore'
import type { ChatAnswer, Finding, IndexResult, IndexStatus, Project, Scan, SyncResult } from './types'

const BASE = import.meta.env.VITE_API_BASE_URL ?? ''

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// Called on any 401 from an authenticated request (expired/revoked token).
let onUnauthorized: () => void = () => {}
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn
}

async function request<T>(path: string, init: RequestInit = {}, auth = true): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('Accept', 'application/json')
  if (init.body) headers.set('Content-Type', 'application/json')
  const token = tokenStore.get()
  if (auth && token) headers.set('Authorization', `Token ${token}`)

  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, { ...init, headers })
  } catch {
    throw new ApiError(0, 'Cannot reach the server. Check that the backend is running.')
  }

  if (res.status === 401 && auth) {
    onUnauthorized()
    throw new ApiError(401, 'Your session has expired. Please sign in again.')
  }
  if (!res.ok) {
    throw new ApiError(res.status, await readError(res))
  }
  return (await res.json()) as T
}

async function readError(res: Response): Promise<string> {
  if (res.status === 404) return 'Not found, or you do not have access to it.'
  if (res.status === 429) return 'Too many attempts. Please wait a minute and try again.'
  try {
    const body = await res.json()
    const first = body?.non_field_errors?.[0] ?? body?.detail ?? body?.repository_url?.[0]
    if (typeof first === 'string') return first
  } catch {
    /* fall through */
  }
  // 5xx without a JSON detail (e.g. Django's HTML error page): keep it generic.
  if (res.status >= 500) return 'The server had a problem. Please try again.'
  return `Request failed (${res.status}).`
}

export const api = {
  login: (username: string, password: string) =>
    request<{ token: string }>(
      '/api/auth/login/',
      { method: 'POST', body: JSON.stringify({ username, password }) },
      false,
    ),
  projects: () => request<Project[]>('/api/projects/'),
  project: (id: string) => request<Project>(`/api/projects/${encodeURIComponent(id)}/`),
  scans: (projectId: string) =>
    request<Scan[]>(`/api/projects/${encodeURIComponent(projectId)}/scans/`),
  setRepository: (projectId: string, repositoryUrl: string) =>
    request<Project>(`/api/projects/${encodeURIComponent(projectId)}/repository/`, {
      method: 'PATCH',
      body: JSON.stringify({ repository_url: repositoryUrl }),
    }),
  syncProject: (projectId: string) =>
    request<SyncResult>(`/api/projects/${encodeURIComponent(projectId)}/sync/`, { method: 'POST' }),
  setAiChat: (projectId: string, enabled: boolean) =>
    request<Project>(`/api/projects/${encodeURIComponent(projectId)}/settings/`, {
      method: 'PATCH',
      body: JSON.stringify({ ai_chat_enabled: enabled }),
    }),
  indexStatus: (projectId: string) =>
    request<IndexStatus>(`/api/projects/${encodeURIComponent(projectId)}/index/`),
  indexProject: (projectId: string) =>
    request<IndexResult>(`/api/projects/${encodeURIComponent(projectId)}/index/`, { method: 'POST' }),
  chat: (projectId: string, question: string) =>
    request<ChatAnswer>(`/api/projects/${encodeURIComponent(projectId)}/chat/`, {
      method: 'POST',
      body: JSON.stringify({ question }),
    }),
  findings: (projectId: string, scanId: string) =>
    request<Finding[]>(
      `/api/projects/${encodeURIComponent(projectId)}/scans/${encodeURIComponent(scanId)}/findings/`,
    ),
}
