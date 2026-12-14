import type {
  ChangePasswordPayload,
  MessageResponse,
  TokenPair,
  UpdateProfilePayload,
  User,
} from '@/types/auth'
import { authFetch } from '@/services/api'

const BASE_URL = '/api/user'

export const userService = {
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

  async resendEmailChange(): Promise<MessageResponse> {
    return authFetch<MessageResponse>(`${BASE_URL}/me/resend-email-change`, {
      method: 'POST',
    })
  },

  async cancelPendingEmail(): Promise<User> {
    return authFetch<User>(`${BASE_URL}/me/pending-email`, {
      method: 'DELETE',
    })
  },
}
