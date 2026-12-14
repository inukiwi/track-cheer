import type {
  ChangePasswordPayload,
  LoginPayload,
  MessageResponse,
  RegisterPayload,
  RegisterResult,
  UpdateProfilePayload,
  User,
} from '@/types/auth'
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { clearTokens, getAccessToken, getRefreshToken, setTokens } from '@/services/api'
import { authService } from '@/services/auth'
import { userService } from '@/services/user'
import { getUserDisplayName } from '@/utils/user'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<User | null>(null)
  const initialized = ref(false)
  const loading = ref(false)
  const registrationEnabled = ref<boolean | null>(null)
  const emailEnabled = ref<boolean | null>(null)
  const requireEmailVerification = ref<boolean | null>(null)
  let authConfigPromise: Promise<boolean | null> | null = null

  const isAuthenticated = computed(() => user.value !== null)
  const displayName = computed(() => getUserDisplayName(user.value))

  async function loadAuthConfig(force = false): Promise<boolean | null> {
    if (!force && registrationEnabled.value !== null && emailEnabled.value !== null) {
      return registrationEnabled.value
    }
    if (authConfigPromise) {
      return authConfigPromise
    }

    authConfigPromise = (async () => {
      try {
        const config = await authService.getConfig()
        registrationEnabled.value = config.allow_registration
        emailEnabled.value = config.email_enabled
        requireEmailVerification.value = config.require_email_verification
        return registrationEnabled.value
      } finally {
        authConfigPromise = null
      }
    })()

    return authConfigPromise
  }

  async function initialize(): Promise<void> {
    if (initialized.value) return

    if (getAccessToken() || getRefreshToken()) {
      loading.value = true
      try {
        user.value = await userService.getMe()
      } catch {
        clearTokens()
        user.value = null
      } finally {
        loading.value = false
      }
    }

    initialized.value = true
  }

  async function login(payload: LoginPayload): Promise<void> {
    loading.value = true
    try {
      const tokens = await authService.login(payload)
      setTokens(tokens.access_token, tokens.refresh_token)
      user.value = await userService.getMe()
      initialized.value = true
    } catch (err) {
      clearTokens()
      user.value = null
      throw err
    } finally {
      loading.value = false
    }
  }

  async function register(payload: RegisterPayload): Promise<RegisterResult> {
    loading.value = true
    let created: User
    try {
      created = await authService.register(payload)
    } catch (err) {
      loading.value = false
      throw err
    }

    if (!created.email_verified) {
      loading.value = false
      return 'verification_required'
    }

    try {
      const tokens = await authService.login({
        email: payload.email,
        password: payload.password,
      })
      setTokens(tokens.access_token, tokens.refresh_token)
      user.value = await userService.getMe()
      initialized.value = true
      return 'logged_in'
    } catch {
      clearTokens()
      user.value = null
      return 'created'
    } finally {
      loading.value = false
    }
  }

  function clearSession(): void {
    clearTokens()
    user.value = null
  }

  async function logout(): Promise<void> {
    const refreshToken = getRefreshToken()
    clearSession()

    if (refreshToken) {
      try {
        await authService.logout(refreshToken)
      } catch {
        // Local session is already cleared; ignore network errors on logout
      }
    }
  }

  async function refreshUser(): Promise<User | null> {
    if (!getAccessToken() && !getRefreshToken()) {
      user.value = null
      return null
    }
    try {
      const fresh = await userService.getMe()
      user.value = fresh
      return fresh
    } catch {
      clearSession()
      return null
    }
  }

  async function updateProfile(payload: UpdateProfilePayload): Promise<User> {
    const updated = await userService.updateMe(payload)
    user.value = updated
    return updated
  }

  async function resendEmailChange(): Promise<MessageResponse> {
    return userService.resendEmailChange()
  }

  async function cancelPendingEmail(): Promise<User> {
    const updated = await userService.cancelPendingEmail()
    user.value = updated
    return updated
  }

  async function changePassword(payload: ChangePasswordPayload): Promise<void> {
    const tokens = await userService.changePassword(payload)
    setTokens(tokens.access_token, tokens.refresh_token)
  }

  return {
    user,
    initialized,
    loading,
    registrationEnabled,
    emailEnabled,
    requireEmailVerification,
    isAuthenticated,
    displayName,
    initialize,
    loadAuthConfig,
    login,
    register,
    clearSession,
    logout,
    refreshUser,
    updateProfile,
    resendEmailChange,
    cancelPendingEmail,
    changePassword,
  }
})
