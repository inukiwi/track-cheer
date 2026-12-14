import type { TokenPair } from '@/types/auth'

export const TOKEN_KEY = 'track_cheer_token'
export const REFRESH_TOKEN_KEY = 'track_cheer_refresh_token'

let refreshPromise: Promise<string | null> | null = null

export function getAccessToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function getRefreshToken(): string | null {
  return localStorage.getItem(REFRESH_TOKEN_KEY)
}

export function setTokens(accessToken: string, refreshToken: string): void {
  localStorage.setItem(TOKEN_KEY, accessToken)
  localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken)
}

export function clearTokens(): void {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(REFRESH_TOKEN_KEY)
}

export class ApiError extends Error {
  readonly status: number
  readonly code?: string

  constructor(message: string, status: number, code?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

export async function handleResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let errorMessage = `Request failed (${response.status})`
    let errorCode: string | undefined
    try {
      const data = await response.json()
      if (typeof data.code === 'string') {
        errorCode = data.code
      }
      if (typeof data.detail === 'string') {
        errorMessage = data.detail
      } else if (Array.isArray(data.detail)) {
        errorMessage = data.detail
          .map((item: { msg?: string }) => item.msg || 'Validation error')
          .join(', ')
      }
    } catch {
      // Fallback to status-based message when response body is not JSON
    }
    throw new ApiError(errorMessage, response.status, errorCode)
  }

  if (response.status === 204) {
    return undefined as T
  }

  return response.json() as Promise<T>
}

export function isTokenExpired(token: string, bufferSeconds = 5): boolean {
  try {
    const payloadBase64 = token.split('.', 2)[1]
    if (!payloadBase64) return true
    const normalized = payloadBase64.replace(/-/g, '+').replace(/_/g, '/')
    const payload = JSON.parse(atob(normalized)) as { exp?: number }
    if (typeof payload.exp !== 'number') return true
    return Date.now() >= (payload.exp - bufferSeconds) * 1000
  } catch {
    return true
  }
}

export async function refreshAccessToken(): Promise<string | null> {
  const currentRefreshToken = getRefreshToken()
  if (!currentRefreshToken) {
    clearTokens()
    return null
  }

  if (refreshPromise) {
    return refreshPromise
  }

  refreshPromise = (async () => {
    try {
      const response = await fetch('/api/auth/refresh', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: currentRefreshToken }),
      })

      if (!response.ok) {
        clearTokens()
        return null
      }

      const data = (await response.json()) as TokenPair
      setTokens(data.access_token, data.refresh_token)
      return data.access_token
    } catch {
      clearTokens()
      return null
    } finally {
      refreshPromise = null
    }
  })()

  return refreshPromise
}

export async function authFetch<T>(
  url: string,
  options: RequestInit = {},
  retryOnUnauthorized = true,
): Promise<T> {
  let token = getAccessToken()

  if ((!token || isTokenExpired(token)) && getRefreshToken()) {
    token = await refreshAccessToken()
  }

  const buildHeaders = (bearerToken: string | null): Headers => {
    const headers = new Headers(options.headers || {})
    if (bearerToken && !headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${bearerToken}`)
    }
    return headers
  }

  const response = await fetch(url, {
    ...options,
    headers: buildHeaders(token),
  })

  if (response.status === 401 && retryOnUnauthorized && getRefreshToken()) {
    const nextToken = await refreshAccessToken()
    if (nextToken) {
      const retryResponse = await fetch(url, {
        ...options,
        headers: buildHeaders(nextToken),
      })
      return handleResponse<T>(retryResponse)
    }
  }

  return handleResponse<T>(response)
}
