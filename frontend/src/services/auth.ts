import type { AuthConfig, LoginPayload, RegisterPayload, TokenPair, User } from '@/types/auth'
import { authFetch, handleResponse } from '@/services/api'

const BASE_URL = '/api/auth'

export const authService = {
  async getConfig(): Promise<AuthConfig> {
    const response = await fetch(`${BASE_URL}/config`)
    return handleResponse<AuthConfig>(response)
  },

  async register(payload: RegisterPayload): Promise<User> {
    const response = await fetch(`${BASE_URL}/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        username: payload.username,
        email: payload.email,
        password: payload.password,
      }),
    })
    return handleResponse<User>(response)
  },

  async login(payload: LoginPayload): Promise<TokenPair> {
    const response = await fetch(`${BASE_URL}/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: payload.email,
        password: payload.password,
      }),
    })
    return handleResponse<TokenPair>(response)
  },

  async logout(refreshToken: string): Promise<void> {
    const response = await fetch(`${BASE_URL}/logout`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken }),
    })
    await handleResponse<void>(response)
  },

  async getMe(): Promise<User> {
    return authFetch<User>(`${BASE_URL}/me`)
  },
}
