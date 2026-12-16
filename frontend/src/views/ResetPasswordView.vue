<template>
  <main class="auth-page">
    <m3e-card class="auth-card">
      <div slot="header" class="auth-header">
        <div class="brand-row">
          <BrandMark :size="28" />
          <m3e-heading level="1" size="medium" variant="headline">Track &amp; Cheer</m3e-heading>
        </div>
        <p class="subtitle">Choose a new password</p>
      </div>

      <div v-if="!token" slot="content" class="auth-form">
        <m3e-callout variant="error">
          <m3e-icon slot="icon" name="error" />
          <span slot="label">Invalid reset link</span>
          Missing password reset token. Please request a new password reset email.
        </m3e-callout>

        <m3e-button
          class="submit-button"
          type="button"
          variant="filled"
          @click="goToForgotPassword"
        >
          Request reset link
        </m3e-button>
      </div>

      <div v-else-if="resetSuccessMessage" slot="content" class="auth-form">
        <m3e-callout variant="secondary">
          <m3e-icon slot="icon" name="check_circle" />
          <span slot="label">Password updated</span>
          {{ resetSuccessMessage }}
        </m3e-callout>

        <m3e-button
          class="submit-button"
          type="button"
          variant="filled"
          @click="goToLogin"
        >
          Sign in
        </m3e-button>
      </div>

      <form v-else ref="formRef" slot="content" class="auth-form" @submit.prevent="handleSubmit">
        <m3e-form-field class="auth-form-field" variant="outlined">
          <label slot="label" for="reset-new-password">New password</label>
          <input
            id="reset-new-password"
            v-model="newPassword"
            autocomplete="new-password"
            maxlength="128"
            minlength="8"
            required
            :type="showPassword ? 'text' : 'password'"
            @input="clearConfirmError"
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
          class="auth-form-field"
          :error="Boolean(confirmPasswordError)"
          variant="outlined"
        >
          <label slot="label" for="reset-confirm-password">Confirm new password</label>
          <input
            id="reset-confirm-password"
            v-model="confirmPassword"
            autocomplete="new-password"
            maxlength="128"
            required
            :type="showConfirmPassword ? 'text' : 'password'"
            @input="clearConfirmError"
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
          <span slot="error">{{ confirmPasswordError || 'Please confirm your new password' }}</span>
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
          {{ submitting ? 'Resetting…' : 'Reset password' }}
        </m3e-button>

        <p class="auth-footer">
          Need a new link?
          <router-link class="auth-link" :to="{ name: 'forgot-password' }">
            Request another
          </router-link>
        </p>
      </form>
    </m3e-card>
  </main>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import BrandMark from '@/components/BrandMark.vue'
import { authService } from '@/services/auth'
import { useAuthStore } from '@/stores/auth'

const authStore = useAuthStore()
const route = useRoute()
const router = useRouter()

const formRef = ref<HTMLFormElement | null>(null)
const newPassword = ref('')
const confirmPassword = ref('')
const showPassword = ref(false)
const showConfirmPassword = ref(false)
const confirmPasswordError = ref('')
const submitting = ref(false)
const errorMessage = ref('')
const resetSuccessMessage = ref('')

const token = computed(() => (typeof route.query.token === 'string' ? route.query.token.trim() : ''))

function clearConfirmError(): void {
  if (confirmPasswordError.value) {
    confirmPasswordError.value = ''
  }
}

function submitForm(): void {
  if (formRef.value && !formRef.value.reportValidity()) return
  if (newPassword.value !== confirmPassword.value) {
    confirmPasswordError.value = 'Passwords do not match'
    return
  }
  void handleSubmit()
}

async function handleSubmit(): Promise<void> {
  if (submitting.value || !token.value || newPassword.value !== confirmPassword.value) return
  errorMessage.value = ''
  confirmPasswordError.value = ''
  submitting.value = true
  try {
    const response = await authService.resetPassword({
      token: token.value,
      new_password: newPassword.value,
    })
    authStore.clearSession()
    resetSuccessMessage.value = response.detail
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to reset password'
  } finally {
    submitting.value = false
  }
}

async function goToLogin(): Promise<void> {
  await router.push({ name: 'login' })
}

async function goToForgotPassword(): Promise<void> {
  await router.push({ name: 'forgot-password' })
}
</script>

<style scoped>
.auth-page {
  min-height: 100dvh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1rem;
}

.auth-card {
  width: 100%;
  max-width: 24rem;
}

.auth-header {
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

.auth-form {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.auth-form-field {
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
</style>
