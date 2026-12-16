<template>
  <main class="register-page">
    <m3e-card class="register-card">
      <div slot="header" class="register-header">
        <div class="brand-row">
          <BrandMark :size="28" />
          <m3e-heading level="1" size="medium" variant="headline">Track &amp; Cheer</m3e-heading>
        </div>
        <p class="subtitle">Create your account</p>
      </div>

      <div v-if="checkingConfig" slot="content" class="state-center">
        <m3e-loading-indicator />
      </div>

      <div v-else-if="configError" slot="content" class="register-form">
        <p class="error-banner" role="alert">
          {{ configError }}
        </p>

        <m3e-button
          class="submit-button"
          type="button"
          variant="tonal"
          @click="checkRegistrationStatus(true)"
        >
          Retry
        </m3e-button>

        <p class="auth-footer">
          <router-link class="auth-link" :to="loginLink">Back to sign in</router-link>
        </p>
      </div>

      <div v-else-if="configStore.registrationEnabled === false" slot="content" class="register-form">
        <m3e-callout variant="secondary">
          <m3e-icon slot="icon" name="info" />
          <span slot="label">Registration is disabled</span>
          New account registrations are currently disabled. Please sign in with an existing account.
        </m3e-callout>

        <m3e-button
          class="submit-button"
          type="button"
          variant="filled"
          @click="goToLogin"
        >
          Back to sign in
        </m3e-button>
      </div>

      <div v-else-if="verificationEmail" slot="content" class="register-form">
        <m3e-callout variant="secondary">
          <m3e-icon slot="icon" name="mark_email_unread" />
          <span slot="label">Check your email</span>
          We sent a verification link to <strong>{{ verificationEmail }}</strong>. Please click the
          link in that email before signing in.
        </m3e-callout>

        <p v-if="resendMessage" class="info-banner" role="status">
          {{ resendMessage }}
        </p>

        <p v-if="errorMessage" class="error-banner" role="alert">
          {{ errorMessage }}
        </p>

        <m3e-button
          class="submit-button"
          :disabled="resending"
          type="button"
          variant="tonal"
          @click="handleResendVerification"
        >
          {{ resending ? 'Sending…' : 'Resend verification email' }}
        </m3e-button>

        <m3e-button
          class="submit-button"
          type="button"
          variant="filled"
          @click="goToLogin"
        >
          Back to sign in
        </m3e-button>
      </div>

      <form v-else ref="formRef" slot="content" class="register-form" @submit.prevent="handleSubmit">
        <m3e-form-field
          class="register-form-field"
          :error="Boolean(usernameError)"
          variant="outlined"
        >
          <label slot="label" for="register-username">Username</label>
          <input
            id="register-username"
            v-model.trim="username"
            autocomplete="username"
            :maxlength="MAX_USERNAME_LENGTH"
            :pattern="USERNAME_PATTERN"
            required
            type="text"
            @input="clearUsernameError"
            @keydown.enter.prevent="submitForm"
          >
          <span slot="hint">Letters, numbers, hyphens, and underscores · used in your race links</span>
          <span slot="error">
            {{ usernameError || 'Use only letters, numbers, hyphens, and underscores' }}
          </span>
        </m3e-form-field>

        <m3e-form-field class="register-form-field" variant="outlined">
          <label slot="label" for="register-display-name">Display name (optional)</label>
          <input
            id="register-display-name"
            v-model.trim="displayName"
            autocomplete="name"
            :maxlength="MAX_DISPLAY_NAME_LENGTH"
            type="text"
            @keydown.enter.prevent="submitForm"
          >
          <m3e-icon-button
            id="register-display-name-info"
            slot="suffix"
            aria-label="About display name"
            type="button"
            @click="toggleDisplayNameTooltip"
          >
            <m3e-icon name="info" />
          </m3e-icon-button>
          <span slot="hint">Shown instead of your username</span>
        </m3e-form-field>

        <m3e-form-field class="register-form-field" hide-subscript="always" variant="outlined">
          <label slot="label" for="register-email">Email</label>
          <input
            id="register-email"
            v-model.trim="email"
            autocomplete="email"
            maxlength="254"
            required
            type="email"
            @keydown.enter.prevent="submitForm"
          >
        </m3e-form-field>

        <m3e-form-field class="register-form-field" variant="outlined">
          <label slot="label" for="register-password">Password</label>
          <input
            id="register-password"
            v-model="password"
            autocomplete="new-password"
            maxlength="128"
            minlength="8"
            required
            :type="showPassword ? 'text' : 'password'"
            @input="clearConfirmPasswordError"
            @keydown.enter.prevent="submitForm"
          >
          <m3e-icon-button
            slot="suffix"
            :aria-label="showPassword ? 'Hide password' : 'Show password'"
            type="button"
            @click="showPassword = !showPassword"
          >
            <m3e-icon :name="showPassword ? 'visibility_off' : 'visibility'" />
          </m3e-icon-button>
          <span slot="hint">At least 8 characters</span>
        </m3e-form-field>

        <m3e-form-field
          class="register-form-field"
          :error="Boolean(confirmPasswordError)"
          variant="outlined"
        >
          <label slot="label" for="register-confirm-password">Confirm password</label>
          <input
            id="register-confirm-password"
            v-model="confirmPassword"
            autocomplete="new-password"
            maxlength="128"
            required
            :type="showConfirmPassword ? 'text' : 'password'"
            @input="clearConfirmPasswordError"
            @keydown.enter.prevent="submitForm"
          >
          <m3e-icon-button
            slot="suffix"
            :aria-label="showConfirmPassword ? 'Hide password' : 'Show password'"
            type="button"
            @click="showConfirmPassword = !showConfirmPassword"
          >
            <m3e-icon :name="showConfirmPassword ? 'visibility_off' : 'visibility'" />
          </m3e-icon-button>
          <span slot="error">{{ confirmPasswordError || 'Please confirm your password' }}</span>
        </m3e-form-field>

        <p v-if="errorMessage" class="error-banner" role="alert">
          {{ errorMessage }}
        </p>

        <m3e-button
          class="submit-button"
          :disabled="submitting"
          type="button"
          variant="filled"
          @click="submitForm"
        >
          {{ submitting ? 'Creating account…' : 'Create account' }}
        </m3e-button>

        <p class="auth-footer">
          Already have an account?
          <router-link class="auth-link" :to="loginLink">Sign in</router-link>
        </p>
      </form>

      <m3e-tooltip
        ref="displayNameTooltipRef"
        class="info-tooltip"
        for="register-display-name-info"
        position="above"
      >
        Used on your profile, races, and when you send cheer messages.
      </m3e-tooltip>
    </m3e-card>
  </main>
</template>

<script setup lang="ts">
import type { M3eTooltipElement } from '@m3e/web/tooltip'
import type { RouteLocationRaw } from 'vue-router'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import BrandMark from '@/components/BrandMark.vue'
import { authService } from '@/services/auth'
import { useAuthStore } from '@/stores/auth'
import { useConfigStore } from '@/stores/config'
import { MAX_DISPLAY_NAME_LENGTH } from '@/types/auth'
import {
  MAX_USERNAME_LENGTH,
  normalizeUsername,
  USERNAME_PATTERN,
  validateUsername,
} from '@/utils/user'

const authStore = useAuthStore()
const configStore = useConfigStore()
const router = useRouter()
const route = useRoute()

const formRef = ref<HTMLFormElement | null>(null)
const displayNameTooltipRef = ref<M3eTooltipElement | null>(null)
const username = ref('')
const usernameError = ref('')
const displayName = ref('')
const email = ref('')
const password = ref('')
const confirmPassword = ref('')
const showPassword = ref(false)
const showConfirmPassword = ref(false)
const confirmPasswordError = ref('')
const submitting = ref(false)
const errorMessage = ref('')
const checkingConfig = ref(configStore.registrationEnabled === null)
const configError = ref('')
const verificationEmail = ref('')
const resending = ref(false)
const resendMessage = ref('')

const loginLink = computed<RouteLocationRaw>(() => ({
  name: 'login',
  query: route.query.redirect ? { redirect: route.query.redirect } : undefined,
}))

onMounted(() => {
  if (configStore.registrationEnabled === null) {
    void checkRegistrationStatus()
  }
})

async function checkRegistrationStatus(force = false): Promise<void> {
  checkingConfig.value = true
  configError.value = ''
  try {
    await configStore.loadConfig(force)
  } catch (err) {
    configError.value = err instanceof Error ? err.message : 'Unable to check registration status'
  } finally {
    checkingConfig.value = false
  }
}

async function goToLogin(): Promise<void> {
  await router.push(loginLink.value)
}

function getSafeRedirectTarget(): string {
  const redirect = route.query.redirect
  if (typeof redirect === 'string' && redirect.startsWith('/') && !redirect.startsWith('//')) {
    return redirect
  }
  return '/'
}

function toggleDisplayNameTooltip(): void {
  const tooltip = displayNameTooltipRef.value
  if (!tooltip) return
  if (tooltip.isOpen) {
    tooltip.hide()
  } else {
    tooltip.show()
  }
}

function clearUsernameError(): void {
  if (usernameError.value) {
    usernameError.value = ''
  }
}

function clearConfirmPasswordError(): void {
  if (confirmPasswordError.value) {
    confirmPasswordError.value = ''
  }
}

function submitForm(): void {
  const nextUsernameError = validateUsername(username.value)
  if (nextUsernameError) {
    usernameError.value = nextUsernameError
  }
  if (formRef.value && !formRef.value.reportValidity()) return
  if (nextUsernameError) return
  if (password.value !== confirmPassword.value) {
    confirmPasswordError.value = 'Passwords do not match'
    return
  }
  void handleSubmit()
}

async function handleSubmit(): Promise<void> {
  if (submitting.value || password.value !== confirmPassword.value) return
  const nextUsernameError = validateUsername(username.value)
  if (nextUsernameError) {
    usernameError.value = nextUsernameError
    return
  }

  errorMessage.value = ''
  usernameError.value = ''
  confirmPasswordError.value = ''
  submitting.value = true
  try {
    const result = await authStore.register({
      username: normalizeUsername(username.value),
      display_name: displayName.value || null,
      email: email.value,
      password: password.value,
    })
    if (result === 'logged_in') {
      await router.push(getSafeRedirectTarget())
    } else if (result === 'verification_required') {
      verificationEmail.value = email.value.trim().toLowerCase()
    } else {
      M3eSnackbar.open('Account created. Please sign in.', { duration: 4000 })
      await router.push(loginLink.value)
    }
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to create account'
  } finally {
    submitting.value = false
  }
}

async function handleResendVerification(): Promise<void> {
  if (!verificationEmail.value || resending.value) return
  resending.value = true
  errorMessage.value = ''
  resendMessage.value = ''
  try {
    const response = await authService.resendVerification(verificationEmail.value)
    resendMessage.value = response.detail
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to resend verification email'
  } finally {
    resending.value = false
  }
}
</script>

<style scoped>
.register-page {
  min-height: 100dvh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1rem;
}

.register-card {
  width: 100%;
  max-width: 24rem;
}

.register-header {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin-bottom: 1rem;
}

.brand-row {
  display: flex;
  align-items: center;
  gap: 0.625rem;
}

.subtitle {
  margin: 0;
  color: var(--md-sys-color-on-surface-variant);
}

.register-form {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.state-center {
  display: flex;
  justify-content: center;
  padding-block: 2rem;
}

.register-form-field {
  width: 100%;
}

.error-banner {
  margin: 0;
  padding: 0.75rem 1rem;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-error-container);
  color: var(--md-sys-color-on-error-container);
  font-size: var(--md-sys-typescale-body-medium-font-size);
}

.info-banner {
  margin: 0;
  padding: 0.75rem 1rem;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-secondary-container);
  color: var(--md-sys-color-on-secondary-container);
  font-size: var(--md-sys-typescale-body-medium-font-size);
}

.submit-button {
  width: 100%;
}

.auth-footer {
  margin: 0;
  text-align: center;
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-medium-font-size);
}

.auth-link {
  color: var(--md-sys-color-primary);
  font-weight: 500;
  text-decoration: none;
}

.auth-link:hover {
  text-decoration: underline;
}

.info-tooltip {
  --m3e-tooltip-max-width: 16rem;
}
</style>
