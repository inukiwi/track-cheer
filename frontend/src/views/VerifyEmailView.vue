<template>
  <main class="auth-page">
    <m3e-card class="auth-card">
      <div slot="header" class="auth-header">
        <div class="brand-row">
          <BrandMark :size="28" />
          <m3e-heading level="1" size="medium" variant="headline">Track &amp; Cheer</m3e-heading>
        </div>
        <p class="subtitle">Email verification</p>
      </div>

      <div v-if="verifying" slot="content" class="state-center">
        <m3e-loading-indicator />
      </div>

      <div v-else-if="verifiedMessage" slot="content" class="auth-form">
        <m3e-callout variant="secondary">
          <m3e-icon slot="icon" name="mark_email_read" />
          <span slot="label">Email verified</span>
          {{ verifiedMessage }}
        </m3e-callout>

        <m3e-button
          class="submit-button"
          type="button"
          variant="filled"
          @click="goNext"
        >
          {{ authStore.isAuthenticated ? 'Go to home' : 'Sign in' }}
        </m3e-button>
      </div>

      <div v-else slot="content" class="auth-form">
        <m3e-callout variant="error">
          <m3e-icon slot="icon" name="error" />
          <span slot="label">Verification failed</span>
          {{ errorMessage }}
        </m3e-callout>

        <m3e-button
          class="submit-button"
          type="button"
          variant="filled"
          @click="goNext"
        >
          {{ authStore.isAuthenticated ? 'Go to home' : 'Back to sign in' }}
        </m3e-button>
      </div>
    </m3e-card>
  </main>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import BrandMark from '@/components/BrandMark.vue'
import { authService } from '@/services/auth'
import { useAuthStore } from '@/stores/auth'

const authStore = useAuthStore()
const route = useRoute()
const router = useRouter()

const verifying = ref(true)
const verifiedMessage = ref('')
const errorMessage = ref('')

onMounted(() => {
  void runVerification()
})

async function runVerification(): Promise<void> {
  const token = typeof route.query.token === 'string' ? route.query.token.trim() : ''
  if (!token) {
    verifying.value = false
    errorMessage.value = 'Missing verification token. Please use the link from your email.'
    return
  }

  try {
    const result = await authService.verifyEmail(token)
    if (result.purpose === 'email_change' && authStore.isAuthenticated) {
      await authStore.refreshUser()
    }
    verifiedMessage.value = result.detail
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to verify email address'
  } finally {
    verifying.value = false
  }
}

async function goNext(): Promise<void> {
  await router.push(authStore.isAuthenticated ? { name: 'home' } : { name: 'login' })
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

.state-center {
  display: flex;
  justify-content: center;
  padding-block: 2rem;
}

.submit-button {
  width: 100%;
}
</style>
