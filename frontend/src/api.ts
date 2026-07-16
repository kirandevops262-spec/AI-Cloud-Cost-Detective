import { clearToken, getToken } from './auth'
import type {
  AnalysisResult,
  AuthResponse,
  HistoryItem,
} from './types'

const API_BASE = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'
const WS_BASE = import.meta.env.VITE_WS_URL ?? API_BASE.replace(/^http/, 'ws')

class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

function requireToken(): string {
  const token = getToken()
  if (!token) {
    throw new ApiError('Authentication required', 401)
  }
  return token
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  authRequired = false,
): Promise<T> {
  const headers = new Headers(options.headers)

  if (!headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json')
  }

  if (authRequired) {
    headers.set('Authorization', `Bearer ${requireToken()}`)
  } else {
    const token = getToken()
    if (token) {
      headers.set('Authorization', `Bearer ${token}`)
    }
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  })

  if (!response.ok) {
    if (response.status === 401) {
      clearToken()
    }

    let detail = 'Request failed'
    try {
      const payload = await response.json()
      detail = payload.detail ?? detail
    } catch {
      // ignore JSON parse errors
    }

    throw new ApiError(
      typeof detail === 'string' ? detail : JSON.stringify(detail),
      response.status,
    )
  }

  return response.json() as Promise<T>
}

export async function signup(email: string, password: string): Promise<AuthResponse> {
  return request<AuthResponse>('/api/auth/signup', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
}

export async function login(email: string, password: string): Promise<AuthResponse> {
  return request<AuthResponse>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
}

export async function getResourceGroups(): Promise<string[]> {
  const data = await request<{ resource_groups: string[] }>(
    '/api/resource-groups',
    {},
    true,
  )
  return data.resource_groups
}

export async function runAnalysis(
  resourceGroup: string,
  analysisId: string,
): Promise<AnalysisResult> {
  return request<AnalysisResult>(
    '/api/analyze',
    {
      method: 'POST',
      body: JSON.stringify({
        resource_group: resourceGroup,
        analysis_id: analysisId,
      }),
    },
    true,
  )
}

export async function getHistory(): Promise<HistoryItem[]> {
  const data = await request<{ analyses: HistoryItem[] }>('/api/history', {}, true)
  return data.analyses
}

export function createProgressSocket(analysisId: string): WebSocket {
  const wsUrl = WS_BASE.replace(/\/$/, '')
  return new WebSocket(`${wsUrl}/ws/progress/${analysisId}`)
}

export function waitForSocketOpen(socket: WebSocket, timeoutMs = 5000): Promise<void> {
  if (socket.readyState === WebSocket.OPEN) {
    return Promise.resolve()
  }

  return new Promise((resolve, reject) => {
    const timeout = window.setTimeout(() => {
      cleanup()
      reject(new Error('WebSocket connection timed out'))
    }, timeoutMs)

    const onOpen = () => {
      cleanup()
      resolve()
    }

    const onError = () => {
      cleanup()
      reject(new Error('WebSocket connection failed'))
    }

    const cleanup = () => {
      window.clearTimeout(timeout)
      socket.removeEventListener('open', onOpen)
      socket.removeEventListener('error', onError)
    }

    socket.addEventListener('open', onOpen)
    socket.addEventListener('error', onError)
  })
}

export { ApiError }
