<template>
  <main class="login-page">
    <m3e-card class="login-card">
      <div slot="header" class="login-header">
        <div class="brand-row">
          <BrandMark :size="28" />
          <m3e-heading level="1" size="medium" variant="headline">Track &amp; Cheer</m3e-heading>
        </div>
        <p class="subtitle">Sign in to your account</p>
      </div>

      <form ref="formRef" slot="content" class="login-form" @submit.prevent="handleSubmit">
        <m3e-form-field class="login-form-field" hide-subscript="always" variant="outlined">
          <label slot="label" for="login-email">Email</label>
          <input
            id="login-email"
            v-model.trim="email"
            autocomplete="email"
            required
            type="email"
            @keydown.enter.prevent="submitForm"
          >
        </m3e-form-field>

        <m3e-form-field class="login-form-field" hide-subscript="always" variant="outlined">
          <label slot="label" for="login-password">Password</label>
          <input
            id="login-password"
            v-model="password"
            autocomplete="current-password"
            required
            :type="showPassword ? 'text' : 'password'"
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
        </m3e-form-field>

        <p v-if="errorMessage" class="error-banner" role="alert">
          {{ errorMessage }}
        </p>

        <m3e-button
          v-if="showResendVerification"
          class="submit-button"
          :disabled="resendingVerification"
          type="button"
          variant="tonal"
          @click="handleResendVerification"
        >
          {{ resendingVerification ? 'Sending…' : 'Resend verification email' }}
        </m3e-button>

        <p v-if="resendMessage" class="info-banner" role="status">
          {{ resendMessage }}
        </p>

        <m3e-button
          class="submit-button"
          :disabled="submitting"
          type="button"
          variant="filled"
          @click="submitForm"
        >
          {{ submitting ? 'Signing in…' : 'Sign in' }}
        </m3e-button>

        <p v-if="configStore.emailEnabled === true" class="auth-footer">
          <router-link class="auth-link" :to="{ name: 'forgot-password' }">
            Forgot password?
          </router-link>
        </p>

        <p v-if="configStore.registrationEnabled === true" class="auth-footer">
          Don't have an account?
          <router-link class="auth-link" :to="registerLink">Create one</router-link>
        </p>
      </form>
    </m3e-card>
  </main>
</template>

<script setup lang="ts">
import type { RouteLocationRaw } from 'vue-router'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import BrandMark from '@/components/BrandMark.vue'
import { ApiError } from '@/services/api'
import { authService } from '@/services/auth'
import { useAuthStore } from '@/stores/auth'
import { useConfigStore } from '@/stores/config'

const authStore = useAuthStore()
const configStore = useConfigStore()
const router = useRouter()
const route = useRoute()

const formRef = ref<HTMLFormElement | null>(null)
const email = ref('')
const password = ref('')
const showPassword = ref(false)
const submitting = ref(false)
const errorMessage = ref('')
const showResendVerification = ref(false)
const resendingVerification = ref(false)
const resendMessage = ref('')

const registerLink = computed<RouteLocationRaw>(() => ({
  name: 'register',
  query: route.query.redirect ? { redirect: route.query.redirect } : undefined,
}))

onMounted(() => {
  void configStore.loadConfig().catch(() => {})
})

function getSafeRedirectTarget(): string {
  const redirect = route.query.redirect
  if (typeof redirect === 'string' && redirect.startsWith('/') && !redirect.startsWith('//')) {
    return redirect
  }
  return '/'
}

function submitForm(): void {
  if (formRef.value && !formRef.value.reportValidity()) return
  void handleSubmit()
}

async function handleSubmit(): Promise<void> {
  if (submitting.value) return

  errorMessage.value = ''
  showResendVerification.value = false
  resendMessage.value = ''
  submitting.value = true
  try {
    await authStore.login({
      email: email.value,
      password: password.value,
    })
    await router.push(getSafeRedirectTarget())
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to sign in'
    if (err instanceof ApiError && err.code === 'EMAIL_NOT_VERIFIED') {
      showResendVerification.value = true
    }
  } finally {
    submitting.value = false
  }
}

async function handleResendVerification(): Promise<void> {
  if (!email.value || resendingVerification.value) return
  resendingVerification.value = true
  resendMessage.value = ''
  try {
    const response = await authService.resendVerification(email.value)
    resendMessage.value = response.detail
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to resend verification email'
  } finally {
    resendingVerification.value = false
  }
}
</script>

<style scoped>
.login-page {
  min-height: 100dvh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1rem;
}

.login-card {
  width: 100%;
  max-width: 24rem;
}

.login-header {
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

.login-form {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.login-form-field {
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
</style>
