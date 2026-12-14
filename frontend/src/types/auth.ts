export const MAX_DISPLAY_NAME_LENGTH = 255

export interface User {
  uid: string
  username: string
  display_name: string | null
  email: string
  is_active: boolean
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

export interface AuthConfig {
  allow_registration: boolean
  email_enabled: boolean
  require_email_verification: boolean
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
