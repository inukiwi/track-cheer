<template>
  <div class="tab-panel-stack">
    <m3e-card variant="outlined">
      <form slot="content" class="card-section" @submit.prevent="handleSave">
        <div class="section-heading">
          <m3e-heading level="2" size="medium" variant="title">Email &amp; SMTP</m3e-heading>
          <p class="section-subtitle">
            Configure outbound SMTP for account verification, password resets, and race notifications.
          </p>
        </div>

        <div class="switch-row">
          <div class="switch-text">
            <span class="switch-label">Enable email delivery</span>
            <span class="switch-support">
              Enables email verification on signup, password resets, and email race alerts.
            </span>
          </div>
          <EnvOverrideTooltip
            :block="false"
            env-var="EMAIL_ENABLED"
            :locked="isLocked('email_enabled')"
            position="before"
          >
            <m3e-switch
              aria-label="Enable email delivery"
              :checked="form.email_enabled"
              :disabled="saving || isLocked('email_enabled')"
              icons="selected"
              @change="handleSwitchChange('email_enabled', $event)"
            />
          </EnvOverrideTooltip>
        </div>

        <m3e-divider />

        <div class="field-grid">
          <EnvOverrideTooltip env-var="EMAIL_FROM_ADDRESS" :locked="isLocked('email_from_address')">
            <m3e-form-field variant="outlined">
              <label slot="label" for="admin-email-from-address">From email address</label>
              <input
                id="admin-email-from-address"
                v-model.trim="form.email_from_address"
                :disabled="saving || isLocked('email_from_address')"
                placeholder="noreply@example.com"
                type="email"
              >
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip env-var="EMAIL_FROM_NAME" :locked="isLocked('email_from_name')">
            <m3e-form-field variant="outlined">
              <label slot="label" for="admin-email-from-name">From display name</label>
              <input
                id="admin-email-from-name"
                v-model.trim="form.email_from_name"
                :disabled="saving || isLocked('email_from_name')"
                placeholder="Track & Cheer"
                type="text"
              >
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip env-var="SMTP_HOST" :locked="isLocked('smtp_host')">
            <m3e-form-field variant="outlined">
              <label slot="label" for="admin-smtp-host">SMTP host</label>
              <input
                id="admin-smtp-host"
                v-model.trim="form.smtp_host"
                :disabled="saving || isLocked('smtp_host')"
                placeholder="smtp.example.com"
                type="text"
              >
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip env-var="SMTP_PORT" :locked="isLocked('smtp_port')">
            <m3e-form-field variant="outlined">
              <label slot="label" for="admin-smtp-port">SMTP port</label>
              <input
                id="admin-smtp-port"
                v-model.number="form.smtp_port"
                :disabled="saving || isLocked('smtp_port')"
                max="65535"
                min="1"
                type="number"
              >
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip env-var="SMTP_SECURITY" :locked="isLocked('smtp_security')">
            <m3e-form-field variant="outlined">
              <label slot="label" for="admin-smtp-security">SMTP security</label>
              <m3e-select
                id="admin-smtp-security"
                :disabled="saving || isLocked('smtp_security')"
                :value="form.smtp_security"
                @change="handleSecurityChange"
              >
                <m3e-option value="starttls">STARTTLS (recommended)</m3e-option>
                <m3e-option value="ssl">SSL / TLS</m3e-option>
                <m3e-option value="none">None (unencrypted)</m3e-option>
              </m3e-select>
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip
            env-var="SMTP_TIMEOUT_SECONDS"
            :locked="isLocked('smtp_timeout_seconds')"
          >
            <m3e-form-field variant="outlined">
              <label slot="label" for="admin-smtp-timeout">SMTP timeout (seconds)</label>
              <input
                id="admin-smtp-timeout"
                v-model.number="form.smtp_timeout_seconds"
                :disabled="saving || isLocked('smtp_timeout_seconds')"
                min="1"
                step="0.5"
                type="number"
              >
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip env-var="SMTP_USERNAME" :locked="isLocked('smtp_username')">
            <m3e-form-field variant="outlined">
              <label slot="label" for="admin-smtp-username">SMTP username</label>
              <input
                id="admin-smtp-username"
                v-model.trim="form.smtp_username"
                autocomplete="off"
                :disabled="saving || isLocked('smtp_username')"
                type="text"
              >
            </m3e-form-field>
          </EnvOverrideTooltip>

          <div class="secret-field-block">
            <EnvOverrideTooltip env-var="SMTP_PASSWORD" :locked="isLocked('smtp_password')">
              <m3e-form-field variant="outlined">
                <label slot="label" for="admin-smtp-password">SMTP password</label>
                <input
                  id="admin-smtp-password"
                  v-model="smtpPasswordInput"
                  autocomplete="new-password"
                  :disabled="saving || isLocked('smtp_password')"
                  :placeholder="passwordPlaceholder"
                  :type="showPassword ? 'text' : 'password'"
                  @input="handlePasswordInput"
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
            </EnvOverrideTooltip>
            <div class="secret-meta-row">
              <span
                class="status-pill"
                :class="{
                  'status-pill--ok': settings.smtp_password_set && !clearSmtpPassword,
                  'status-pill--warn': clearSmtpPassword,
                }"
              >
                {{
                  clearSmtpPassword
                    ? 'Will be cleared on save'
                    : settings.smtp_password_set
                      ? 'Password configured'
                      : 'No password saved'
                }}
              </span>
              <m3e-button
                v-if="settings.smtp_password_set && !isLocked('smtp_password')"
                :disabled="saving"
                type="button"
                variant="text"
                @click="toggleClearPassword"
              >
                {{ clearSmtpPassword ? 'Keep saved password' : 'Clear saved password' }}
              </m3e-button>
            </div>
          </div>
        </div>

        <div class="switch-row">
          <div class="switch-text">
            <span class="switch-label">Validate TLS certificates</span>
            <span class="switch-support">
              Disable only for self-signed local mail relays.
            </span>
          </div>
          <EnvOverrideTooltip
            :block="false"
            env-var="SMTP_VALIDATE_CERTS"
            :locked="isLocked('smtp_validate_certs')"
            position="before"
          >
            <m3e-switch
              aria-label="Validate TLS certificates"
              :checked="form.smtp_validate_certs"
              :disabled="saving || isLocked('smtp_validate_certs')"
              icons="selected"
              @change="handleSwitchChange('smtp_validate_certs', $event)"
            />
          </EnvOverrideTooltip>
        </div>

        <m3e-divider />

        <h3 class="subsection-title">Token Lifetimes</h3>
        <div class="field-grid">
          <EnvOverrideTooltip
            env-var="EMAIL_VERIFICATION_TOKEN_EXPIRE_HOURS"
            :locked="isLocked('email_verification_token_expire_hours')"
          >
            <m3e-form-field variant="outlined">
              <label slot="label" for="admin-verify-hours">Email verification expiry (hours)</label>
              <input
                id="admin-verify-hours"
                v-model.number="form.email_verification_token_expire_hours"
                :disabled="saving || isLocked('email_verification_token_expire_hours')"
                min="1"
                type="number"
              >
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip
            env-var="PASSWORD_RESET_TOKEN_EXPIRE_MINUTES"
            :locked="isLocked('password_reset_token_expire_minutes')"
          >
            <m3e-form-field variant="outlined">
              <label slot="label" for="admin-reset-minutes">Password reset expiry (minutes)</label>
              <input
                id="admin-reset-minutes"
                v-model.number="form.password_reset_token_expire_minutes"
                :disabled="saving || isLocked('password_reset_token_expire_minutes')"
                min="5"
                type="number"
              >
            </m3e-form-field>
          </EnvOverrideTooltip>
        </div>

        <m3e-divider />

        <h3 class="subsection-title">Test SMTP Delivery</h3>
        <p class="section-subtitle">
          Sends a test message using the current SMTP values above (even before saving or enabling email).
        </p>
        <div class="test-email-row">
          <m3e-form-field class="test-email-input" variant="outlined">
            <label slot="label" for="admin-test-email-to">Recipient email</label>
            <input
              id="admin-test-email-to"
              v-model.trim="testRecipient"
              :disabled="testingEmail || saving"
              placeholder="you@example.com"
              type="email"
            >
          </m3e-form-field>
          <m3e-button
            :disabled="testingEmail || saving"
            type="button"
            variant="tonal"
            @click="handleSendTestEmail"
          >
            <m3e-icon slot="icon" name="send" />
            {{ testingEmail ? 'Sending…' : 'Send test email' }}
          </m3e-button>
        </div>

        <m3e-callout v-if="errorMessage" variant="error">
          <m3e-icon slot="icon" name="error" />
          {{ errorMessage }}
        </m3e-callout>

        <div class="tab-actions">
          <m3e-button
            :disabled="saving || allLocked"
            type="button"
            variant="text"
            @click="emit('reset', 'email')"
          >
            <m3e-icon slot="icon" name="restart_alt" />
            Reset to defaults
          </m3e-button>
          <div class="tab-actions-end">
            <m3e-button :disabled="saving || allLocked" type="submit" variant="filled">
              <m3e-icon slot="icon" name="save" />
              {{ saving ? 'Saving…' : 'Save changes' }}
            </m3e-button>
          </div>
        </div>
      </form>
    </m3e-card>
  </div>
</template>

<script setup lang="ts">
import type { M3eSelectElement } from '@m3e/web/select'
import type { M3eSwitchElement } from '@m3e/web/switch'
import type {
  AdminSettingsResponse,
  AdminSettingsUpdate,
  EmailSettings,
  SettingsSection,
  SmtpSecurity,
  TestEmailPayload,
} from '@/types/admin'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, reactive, ref, watch } from 'vue'
import EnvOverrideTooltip from '@/components/admin/EnvOverrideTooltip.vue'
import { adminService } from '@/services/admin'
import { useAuthStore } from '@/stores/auth'

const EMAIL_KEYS = [
  'email_enabled',
  'email_from_address',
  'email_from_name',
  'smtp_host',
  'smtp_port',
  'smtp_security',
  'smtp_username',
  'smtp_password',
  'smtp_validate_certs',
  'smtp_timeout_seconds',
  'email_verification_token_expire_hours',
  'password_reset_token_expire_minutes',
] as const

const props = defineProps<{
  settings: EmailSettings
  envOverrides: string[]
}>()

const emit = defineEmits<{
  updated: [settings: AdminSettingsResponse]
  reset: [section: SettingsSection]
}>()

const authStore = useAuthStore()

const form = reactive({
  email_enabled: props.settings.email_enabled,
  email_from_address: props.settings.email_from_address,
  email_from_name: props.settings.email_from_name,
  smtp_host: props.settings.smtp_host,
  smtp_port: props.settings.smtp_port,
  smtp_security: props.settings.smtp_security,
  smtp_username: props.settings.smtp_username,
  smtp_validate_certs: props.settings.smtp_validate_certs,
  smtp_timeout_seconds: props.settings.smtp_timeout_seconds,
  email_verification_token_expire_hours: props.settings.email_verification_token_expire_hours,
  password_reset_token_expire_minutes: props.settings.password_reset_token_expire_minutes,
})

const smtpPasswordInput = ref('')
const clearSmtpPassword = ref(false)
const showPassword = ref(false)
const testRecipient = ref(authStore.user?.email ?? '')
const saving = ref(false)
const testingEmail = ref(false)
const errorMessage = ref('')

watch(
  () => props.settings,
  (next) => {
    form.email_enabled = next.email_enabled
    form.email_from_address = next.email_from_address
    form.email_from_name = next.email_from_name
    form.smtp_host = next.smtp_host
    form.smtp_port = next.smtp_port
    form.smtp_security = next.smtp_security
    form.smtp_username = next.smtp_username
    form.smtp_validate_certs = next.smtp_validate_certs
    form.smtp_timeout_seconds = next.smtp_timeout_seconds
    form.email_verification_token_expire_hours = next.email_verification_token_expire_hours
    form.password_reset_token_expire_minutes = next.password_reset_token_expire_minutes
    smtpPasswordInput.value = ''
    clearSmtpPassword.value = false
    errorMessage.value = ''
  },
  { deep: true },
)

function isLocked(key: string): boolean {
  return props.envOverrides.includes(key)
}

const allLocked = computed(() => EMAIL_KEYS.every((key) => isLocked(key)))

const passwordPlaceholder = computed(() =>
  props.settings.smtp_password_set ? 'Leave blank to keep saved password' : 'Enter SMTP password',
)

function handleSwitchChange(
  field: 'email_enabled' | 'smtp_validate_certs',
  event: Event,
): void {
  const target = event.target as M3eSwitchElement | null
  if (!target) return
  form[field] = Boolean(target.checked)
}

function handleSecurityChange(event: Event): void {
  const target = event.target as M3eSelectElement | null
  const val = target?.value
  if (val === 'starttls' || val === 'ssl' || val === 'none') {
    form.smtp_security = val as SmtpSecurity
  }
}

function handlePasswordInput(): void {
  if (smtpPasswordInput.value !== '') {
    clearSmtpPassword.value = false
  }
}

function toggleClearPassword(): void {
  clearSmtpPassword.value = !clearSmtpPassword.value
  if (clearSmtpPassword.value) {
    smtpPasswordInput.value = ''
  }
}

async function handleSave(): Promise<void> {
  if (saving.value || allLocked.value) return
  saving.value = true
  errorMessage.value = ''

  const payload: AdminSettingsUpdate = {}
  if (!isLocked('email_enabled')) payload.email_enabled = form.email_enabled
  if (!isLocked('email_from_address')) payload.email_from_address = form.email_from_address
  if (!isLocked('email_from_name')) payload.email_from_name = form.email_from_name
  if (!isLocked('smtp_host')) payload.smtp_host = form.smtp_host
  if (!isLocked('smtp_port')) payload.smtp_port = Number(form.smtp_port)
  if (!isLocked('smtp_security')) payload.smtp_security = form.smtp_security
  if (!isLocked('smtp_username')) payload.smtp_username = form.smtp_username
  if (!isLocked('smtp_validate_certs')) payload.smtp_validate_certs = form.smtp_validate_certs
  if (!isLocked('smtp_timeout_seconds')) {
    payload.smtp_timeout_seconds = Number(form.smtp_timeout_seconds)
  }
  if (!isLocked('email_verification_token_expire_hours')) {
    payload.email_verification_token_expire_hours = Number(form.email_verification_token_expire_hours)
  }
  if (!isLocked('password_reset_token_expire_minutes')) {
    payload.password_reset_token_expire_minutes = Number(form.password_reset_token_expire_minutes)
  }
  if (!isLocked('smtp_password')) {
    if (clearSmtpPassword.value) {
      payload.clear_smtp_password = true
    } else if (smtpPasswordInput.value !== '') {
      payload.smtp_password = smtpPasswordInput.value
    }
  }

  try {
    const updated = await adminService.updateSettings(payload)
    emit('updated', updated)
    M3eSnackbar.open('Email settings saved', { duration: 3500 })
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to save email settings'
  } finally {
    saving.value = false
  }
}

async function handleSendTestEmail(): Promise<void> {
  if (testingEmail.value) return
  testingEmail.value = true
  errorMessage.value = ''

  const payload: TestEmailPayload = {
    to_email: testRecipient.value || null,
  }
  if (!isLocked('email_from_address')) payload.email_from_address = form.email_from_address
  if (!isLocked('email_from_name')) payload.email_from_name = form.email_from_name
  if (!isLocked('smtp_host')) payload.smtp_host = form.smtp_host
  if (!isLocked('smtp_port')) payload.smtp_port = Number(form.smtp_port)
  if (!isLocked('smtp_security')) payload.smtp_security = form.smtp_security
  if (!isLocked('smtp_username')) payload.smtp_username = form.smtp_username
  if (!isLocked('smtp_validate_certs')) payload.smtp_validate_certs = form.smtp_validate_certs
  if (!isLocked('smtp_timeout_seconds')) {
    payload.smtp_timeout_seconds = Number(form.smtp_timeout_seconds)
  }
  if (!isLocked('smtp_password')) {
    if (clearSmtpPassword.value) {
      payload.clear_smtp_password = true
    } else if (smtpPasswordInput.value !== '') {
      payload.smtp_password = smtpPasswordInput.value
    }
  }

  try {
    const res = await adminService.sendTestEmail(payload)
    M3eSnackbar.open(res.detail, { duration: 4000 })
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Failed to send test email'
  } finally {
    testingEmail.value = false
  }
}
</script>

<style scoped src="./admin-shared.css"></style>
<style scoped>
.test-email-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem;
}

.test-email-input {
  flex: 1 1 16rem;
}
</style>
