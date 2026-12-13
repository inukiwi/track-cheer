import type {
  ChangePasswordPayload,
  LoginPayload,
  RegisterPayload,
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
  let authConfigPromise: Promise<boolean | null> | null = null

  const isAuthenticated = computed(() => user.value !== null)
  const displayName = computed(() => getUserDisplayName(user.value))

  async function loadAuthConfig(force = false): Promise<boolean | null> {
    if (!force && registrationEnabled.value !== null) {
      return registrationEnabled.value
    }
    if (authConfigPromise) {
      return authConfigPromise
    }

    authConfigPromise = (async () => {
      try {
        const config = await authService.getConfig()
        registrationEnabled.value = config.allow_registration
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

  async function register(payload: RegisterPayload): Promise<boolean> {
    loading.value = true
    try {
      await authService.register(payload)
    } catch (err) {
      loading.value = false
      throw err
    }

    try {
      const tokens = await authService.login({
        email: payload.email,
        password: payload.password,
      })
      setTokens(tokens.access_token, tokens.refresh_token)
      user.value = await userService.getMe()
      initialized.value = true
      return true
    } catch {
      clearTokens()
      user.value = null
      return false
    } finally {
      loading.value = false
    }
  }

  async function logout(): Promise<void> {
    const refreshToken = getRefreshToken()
    clearTokens()
    user.value = null

    if (refreshToken) {
      try {
        await authService.logout(refreshToken)
      } catch {
        // Local session is already cleared; ignore network errors on logout
      }
    }
  }

  async function updateProfile(payload: UpdateProfilePayload): Promise<User> {
    const updated = await userService.updateMe(payload)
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
    isAuthenticated,
    displayName,
    initialize,
    loadAuthConfig,
    login,
    register,
    logout,
    updateProfile,
    changePassword,
  }
})
