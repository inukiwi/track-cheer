<template>
  <main class="auth-page">
    <m3e-card class="auth-card">
      <div slot="header" class="auth-header">
        <div class="brand-row">
          <BrandMark :size="28" />
          <m3e-heading level="1" size="medium" variant="headline">Track &amp; Cheer</m3e-heading>
        </div>
        <p class="subtitle">Reset your password</p>
      </div>

      <div v-if="checkingConfig" slot="content" class="state-center">
        <m3e-loading-indicator />
      </div>

      <div v-else-if="configError" slot="content" class="auth-form">
        <p class="error-banner" role="alert">
          {{ configError }}
        </p>

        <m3e-button
          class="submit-button"
          type="button"
          variant="tonal"
          @click="loadConfig(true)"
        >
          Retry
        </m3e-button>

        <p class="auth-footer">
          <router-link class="auth-link" :to="{ name: 'login' }">Back to sign in</router-link>
        </p>
      </div>

      <div v-else-if="configStore.emailEnabled === false" slot="content" class="auth-form">
        <m3e-callout variant="secondary">
          <m3e-icon slot="icon" name="info" />
          <span slot="label">Email is not configured</span>
          Password reset by email is unavailable because email support is disabled on this server.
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

      <div v-else-if="submittedMessage" slot="content" class="auth-form">
        <m3e-callout variant="secondary">
          <m3e-icon slot="icon" name="mark_email_read" />
          <span slot="label">Check your email</span>
          {{ submittedMessage }}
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

      <form v-else ref="formRef" slot="content" class="auth-form" @submit.prevent="handleSubmit">
        <p class="helper-text">
          Enter your account email address and we'll send you a link to choose a new password.
        </p>

        <m3e-form-field class="auth-form-field" hide-subscript="always" variant="outlined">
          <label slot="label" for="forgot-email">Email</label>
          <input
            id="forgot-email"
            v-model.trim="email"
            autocomplete="email"
            maxlength="254"
            required
            type="email"
            @keydown.enter.prevent="submitForm"
          >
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
          {{ submitting ? 'Sending…' : 'Send reset link' }}
        </m3e-button>

        <p class="auth-footer">
          <router-link class="auth-link" :to="{ name: 'login' }">Back to sign in</router-link>
        </p>
      </form>
    </m3e-card>
  </main>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import BrandMark from '@/components/BrandMark.vue'
import { authService } from '@/services/auth'
import { useConfigStore } from '@/stores/config'

const configStore = useConfigStore()
const router = useRouter()

const formRef = ref<HTMLFormElement | null>(null)
const email = ref('')
const submitting = ref(false)
const errorMessage = ref('')
const submittedMessage = ref('')
const checkingConfig = ref(configStore.emailEnabled === null)
const configError = ref('')

onMounted(() => {
  if (configStore.emailEnabled === null) {
    void loadConfig()
  }
})

async function loadConfig(force = false): Promise<void> {
  checkingConfig.value = true
  configError.value = ''
  try {
    await configStore.loadConfig(force)
  } catch (err) {
    configError.value = err instanceof Error ? err.message : 'Unable to load server configuration'
  } finally {
    checkingConfig.value = false
  }
}

function submitForm(): void {
  if (formRef.value && !formRef.value.reportValidity()) return
  void handleSubmit()
}

async function handleSubmit(): Promise<void> {
  if (submitting.value) return
  errorMessage.value = ''
  submitting.value = true
  try {
    const response = await authService.forgotPassword(email.value)
    submittedMessage.value = response.detail
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to send password reset email'
  } finally {
    submitting.value = false
  }
}

async function goToLogin(): Promise<void> {
  await router.push({ name: 'login' })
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

.helper-text {
  margin: 0;
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-medium-font-size);
}

.auth-form {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.state-center {
  display: flex;
  justify-content: center;
  padding-block: 2rem;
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
