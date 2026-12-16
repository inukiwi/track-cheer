import type {
  ChangePasswordPayload,
  MessageResponse,
  NotificationPreferences,
  NotificationPreferencesUpdate,
  PublicUserProfile,
  PushSubscriptionCreatePayload,
  PushSubscriptionRecord,
  SubscriptionPreferencesPayload,
  TokenPair,
  UpdateProfilePayload,
  User,
  UserSubscription,
} from '@/types/auth'
import { authFetch, handleResponse } from '@/services/api'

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

  async getPublicProfile(username: string, authenticated: boolean): Promise<PublicUserProfile> {
    const encoded = encodeURIComponent(username.trim())
    const url = `${BASE_URL}/${encoded}`
    if (authenticated) {
      return authFetch<PublicUserProfile>(url)
    }
    const response = await fetch(url)
    return handleResponse<PublicUserProfile>(response)
  },

  async listSubscriptions(): Promise<UserSubscription[]> {
    return authFetch<UserSubscription[]>(`${BASE_URL}/me/subscriptions`)
  },

  async subscribeToUser(
    username: string,
    prefs?: SubscriptionPreferencesPayload,
  ): Promise<UserSubscription> {
    const encoded = encodeURIComponent(username.trim())
    const init: RequestInit = { method: 'POST' }
    if (prefs) {
      init.headers = { 'Content-Type': 'application/json' }
      init.body = JSON.stringify(prefs)
    }
    return authFetch<UserSubscription>(`${BASE_URL}/me/subscriptions/${encoded}`, init)
  },

  async updateSubscription(
    username: string,
    prefs: Partial<SubscriptionPreferencesPayload>,
  ): Promise<UserSubscription> {
    const encoded = encodeURIComponent(username.trim())
    return authFetch<UserSubscription>(`${BASE_URL}/me/subscriptions/${encoded}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(prefs),
    })
  },

  async unsubscribeFromUser(username: string): Promise<void> {
    const encoded = encodeURIComponent(username.trim())
    return authFetch<void>(`${BASE_URL}/me/subscriptions/${encoded}`, {
      method: 'DELETE',
    })
  },

  async getNotificationPreferences(): Promise<NotificationPreferences> {
    return authFetch<NotificationPreferences>(`${BASE_URL}/me/notifications`)
  },

  async updateNotificationPreferences(
    payload: NotificationPreferencesUpdate,
  ): Promise<NotificationPreferences> {
    return authFetch<NotificationPreferences>(`${BASE_URL}/me/notifications`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },

  async listPushSubscriptions(): Promise<PushSubscriptionRecord[]> {
    return authFetch<PushSubscriptionRecord[]>(`${BASE_URL}/me/push-subscriptions`)
  },

  async registerPushSubscription(
    payload: PushSubscriptionCreatePayload,
  ): Promise<PushSubscriptionRecord> {
    return authFetch<PushSubscriptionRecord>(`${BASE_URL}/me/push-subscriptions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },

  async unregisterPushEndpoint(endpoint: string): Promise<void> {
    return authFetch<void>(`${BASE_URL}/me/push-subscriptions/unsubscribe`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ endpoint }),
    })
  },

  async deletePushSubscription(subscriptionUid: string): Promise<void> {
    const encoded = encodeURIComponent(subscriptionUid)
    return authFetch<void>(`${BASE_URL}/me/push-subscriptions/${encoded}`, {
      method: 'DELETE',
    })
  },
}
