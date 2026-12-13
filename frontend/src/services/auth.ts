import type {
  AuthConfig,
  ChangePasswordPayload,
  LoginPayload,
  RegisterPayload,
  TokenPair,
  UpdateProfilePayload,
  User,
} from '@/types/auth'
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
        display_name: payload.display_name?.trim() || null,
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

  async updateMe(payload: UpdateProfilePayload): Promise<User> {
    const body: UpdateProfilePayload = {}
    if (payload.display_name !== undefined) {
      body.display_name = payload.display_name
    }
    if (payload.email !== undefined) {
      body.email = payload.email
    }
    if (payload.current_password !== undefined) {
      body.current_password = payload.current_password
    }

    return authFetch<User>(`${BASE_URL}/me`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  },

  async changePassword(payload: ChangePasswordPayload): Promise<TokenPair> {
    return authFetch<TokenPair>(`${BASE_URL}/me/password`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        current_password: payload.current_password,
        new_password: payload.new_password,
      }),
    })
  },
}
