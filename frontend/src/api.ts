import { clearToken, getToken } from './auth'
import type {
  AnalysisResult,
  AuthResponse,
  HistoryItem,
} from './types'

const API_BASE = 'http://localhost:8000'

class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken()
  const headers = new Headers(options.headers)

  if (!headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json')
  }

  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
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
  const data = await request<{ resource_groups: string[] }>('/api/resource-groups')
  return data.resource_groups
}

export async function runAnalysis(
  resourceGroup: string,
  analysisId: string,
): Promise<AnalysisResult> {
  return request<AnalysisResult>('/api/analyze', {
    method: 'POST',
    body: JSON.stringify({
      resource_group: resourceGroup,
      analysis_id: analysisId,
    }),
  })
}

export async function getHistory(): Promise<HistoryItem[]> {
  const data = await request<{ analyses: HistoryItem[] }>('/api/history')
  return data.analyses
}

export function createProgressSocket(analysisId: string): WebSocket {
  return new WebSocket(`ws://localhost:8000/ws/progress/${analysisId}`)
}

export { ApiError }
