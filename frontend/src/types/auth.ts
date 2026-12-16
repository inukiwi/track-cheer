import type { Race, RaceSessionType, RaceStatus } from '@/types/race'

export const MAX_DISPLAY_NAME_LENGTH = 255

export interface User {
  uid: string
  username: string
  display_name: string | null
  email: string
  is_active: boolean
  is_admin: boolean
  email_verified: boolean
  pending_email: string | null
}

export interface TokenPair {
  access_token: string
  refresh_token: string
  token_type: string
}

export interface LoginPayload {
  email: string
  password: string
}

export interface RegisterPayload {
  username: string
  display_name?: string | null
  email: string
  password: string
}

export interface UpdateProfilePayload {
  display_name?: string | null
  email?: string
  current_password?: string
}

export interface ChangePasswordPayload {
  current_password: string
  new_password: string
}

export interface AppConfig {
  allow_registration: boolean
  email_enabled: boolean
  require_email_verification: boolean
  webpush_enabled: boolean
  vapid_public_key: string | null
  prerace_notification_minutes: number
  practice_retention_hours?: number
  cheer_text_max_length?: number
  cheer_audio_max_duration_seconds?: number
  cheer_audio_max_file_size_bytes?: number
  gpx_max_file_size_bytes?: number
  gpx_max_points?: number
}

export interface SubscribedRaceSummary {
  uid: string
  slug: string
  name: string
  session_type?: RaceSessionType
  status: RaceStatus
  scheduled_start_at: string | null
}

export interface SubscriptionPreferencesPayload {
  subscribe_races: boolean
  subscribe_practice: boolean
}

export interface UserSubscription {
  user_uid: string
  username: string
  display_name: string | null
  subscribe_races: boolean
  subscribe_practice: boolean
  created_at: string
  live_race: SubscribedRaceSummary | null
  next_scheduled_race: SubscribedRaceSummary | null
}

export interface PublicUserProfile {
  uid: string
  username: string
  display_name: string | null
  subscriber_count: number
  is_subscribed: boolean
  subscribe_races: boolean
  subscribe_practice: boolean
  is_self: boolean
  active_session?: SubscribedRaceSummary | null
  races: Race[]
}

export interface NotificationPreferences {
  notify_email: boolean
  notify_web_push: boolean
  notify_race_starting_soon: boolean
  notify_race_started: boolean
  push_subscription_count: number
}

export interface NotificationPreferencesUpdate {
  notify_email?: boolean
  notify_web_push?: boolean
  notify_race_starting_soon?: boolean
  notify_race_started?: boolean
}

export interface PushSubscriptionRecord {
  uid: string
  endpoint: string
  user_agent: string | null
  created_at: string
  last_used_at: string | null
}

export interface PushSubscriptionCreatePayload {
  endpoint: string
  keys: {
    p256dh: string
    auth: string
  }
  user_agent?: string | null
}

export interface MessageResponse {
  detail: string
}

export interface VerifyEmailResponse {
  purpose: 'email_verification' | 'email_change'
  email: string
  detail: string
}

export interface ResetPasswordPayload {
  token: string
  new_password: string
}

export type RegisterResult = 'logged_in' | 'verification_required' | 'created'
