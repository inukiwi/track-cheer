export type SettingsSection = 'general' | 'email' | 'webpush' | 'limits'
export type SmtpSecurity = 'starttls' | 'ssl' | 'none'

export interface GeneralSettings {
  app_base_url: string
  allow_registration: boolean
}

export interface EmailSettings {
  email_enabled: boolean
  email_from_address: string
  email_from_name: string
  smtp_host: string
  smtp_port: number
  smtp_security: SmtpSecurity
  smtp_username: string
  smtp_password_set: boolean
  smtp_validate_certs: boolean
  smtp_timeout_seconds: number
  email_verification_token_expire_hours: number
  password_reset_token_expire_minutes: number
}

export interface WebPushSettings {
  webpush_enabled: boolean
  vapid_public_key: string
  vapid_private_key_set: boolean
  vapid_subject: string
  webpush_timeout_seconds: number
  prerace_notification_minutes: number
}

export interface LimitsSettings {
  telemetry_timeout_seconds: number
  practice_session_retention_hours: number
  max_telemetry_batch_size: number
  cheer_text_max_length: number
  cheer_audio_max_duration_seconds: number
  cheer_audio_max_file_size_bytes: number
  gpx_max_file_size_bytes: number
  gpx_max_points: number
}

export interface AdminSettingsResponse {
  general: GeneralSettings
  email: EmailSettings
  webpush: WebPushSettings
  limits: LimitsSettings
  env_overrides: string[]
  push_subscription_count: number
}

export interface AdminSettingsUpdate {
  app_base_url?: string
  allow_registration?: boolean

  email_enabled?: boolean
  email_from_address?: string
  email_from_name?: string
  smtp_host?: string
  smtp_port?: number
  smtp_security?: SmtpSecurity
  smtp_username?: string
  smtp_password?: string
  clear_smtp_password?: boolean
  smtp_validate_certs?: boolean
  smtp_timeout_seconds?: number
  email_verification_token_expire_hours?: number
  password_reset_token_expire_minutes?: number

  webpush_enabled?: boolean
  vapid_public_key?: string
  vapid_private_key?: string
  clear_vapid_private_key?: boolean
  vapid_subject?: string
  webpush_timeout_seconds?: number
  prerace_notification_minutes?: number

  telemetry_timeout_seconds?: number
  practice_session_retention_hours?: number
  max_telemetry_batch_size?: number
  cheer_text_max_length?: number
  cheer_audio_max_duration_seconds?: number
  cheer_audio_max_file_size_bytes?: number
  gpx_max_file_size_bytes?: number
  gpx_max_points?: number
}

export interface TestEmailPayload {
  to_email?: string | null
  email_from_address?: string
  email_from_name?: string
  smtp_host?: string
  smtp_port?: number
  smtp_security?: SmtpSecurity
  smtp_username?: string
  smtp_password?: string
  clear_smtp_password?: boolean
  smtp_validate_certs?: boolean
  smtp_timeout_seconds?: number
}

export interface GenerateVapidResponse {
  vapid_public_key: string
  vapid_private_key_set: boolean
  cleared_subscriptions: number
  settings: AdminSettingsResponse
}

export interface AdminUser {
  uid: string
  username: string
  display_name: string | null
  email: string
  is_active: boolean
  is_admin: boolean
  email_verified: boolean
  email_verified_at: string | null
  pending_email: string | null
}

export interface AdminUserListResponse {
  users: AdminUser[]
}

export interface AdminUserUpdate {
  is_admin?: boolean
  is_active?: boolean
  email_verified?: boolean
}
