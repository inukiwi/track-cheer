<template>
  <div class="tab-panel-stack">
    <m3e-card variant="outlined">
      <form slot="content" class="card-section" @submit.prevent="handleSave">
        <div class="section-heading">
          <m3e-heading level="2" size="medium" variant="title">
            Web Push &amp; Notifications
          </m3e-heading>
          <p class="section-subtitle">
            Manage VAPID keys for browser push alerts and pre-race notification timing.
          </p>
        </div>

        <div class="switch-row">
          <div class="switch-text">
            <span class="switch-label">Enable Web Push notifications</span>
            <span class="switch-support">
              Allows subscribers to receive browser push alerts on desktop and mobile.
            </span>
          </div>
          <EnvOverrideTooltip
            :block="false"
            env-var="WEBPUSH_ENABLED"
            :locked="isLocked('webpush_enabled')"
            position="before"
          >
            <m3e-switch
              aria-label="Enable Web Push notifications"
              :checked="form.webpush_enabled"
              :disabled="saving || generating || isLocked('webpush_enabled')"
              icons="selected"
              @change="handleWebPushEnabledChange"
            />
          </EnvOverrideTooltip>
        </div>

        <m3e-divider />

        <div class="vapid-banner">
          <div class="vapid-banner-text">
            <span class="switch-label">VAPID Key Pair</span>
            <span class="switch-support">
              {{
                pushSubscriptionCount > 0
                  ? `${pushSubscriptionCount} browser push subscription(s) currently registered`
                  : 'Generate a P-256 VAPID key pair automatically, or paste existing keys below.'
              }}
            </span>
          </div>
          <EnvOverrideTooltip
            :block="false"
            env-var="VAPID_KEYS"
            :locked="vapidKeysLocked"
            message="VAPID keys are overridden by environment variables"
            position="before"
          >
            <m3e-button
              :disabled="saving || generating || vapidKeysLocked"
              type="button"
              variant="tonal"
              @click="handleGenerateClick"
            >
              <m3e-icon slot="icon" name="key" />
              {{
                generating
                  ? 'Generating…'
                  : hasExistingVapidKeys
                    ? 'Regenerate VAPID keys'
                    : 'Generate VAPID keys'
              }}
            </m3e-button>
          </EnvOverrideTooltip>
        </div>

        <div class="field-grid">
          <EnvOverrideTooltip env-var="VAPID_SUBJECT" :locked="isLocked('vapid_subject')">
            <m3e-form-field hide-subscript="never" variant="outlined">
              <label slot="label" for="admin-vapid-subject">VAPID subject</label>
              <input
                id="admin-vapid-subject"
                v-model.trim="form.vapid_subject"
                :disabled="saving || generating || isLocked('vapid_subject')"
                placeholder="mailto:admin@example.com"
                type="text"
              >
              <span slot="hint">
                Contact email (mailto:...) or https:// site URL sent to push services so they can
                reach the server operator.
              </span>
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip
            env-var="PRERACE_NOTIFICATION_MINUTES"
            :locked="isLocked('prerace_notification_minutes')"
          >
            <m3e-form-field hide-subscript="never" variant="outlined">
              <label slot="label" for="admin-prerace-minutes">
                Pre-race alert lead time (minutes)
              </label>
              <input
                id="admin-prerace-minutes"
                v-model.number="form.prerace_notification_minutes"
                :disabled="saving || generating || isLocked('prerace_notification_minutes')"
                max="1440"
                min="1"
                type="number"
              >
              <span slot="hint">
                Minutes before a scheduled race starts to send "starting soon" email and push alerts
                (1–1,440).
              </span>
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip
            env-var="WEBPUSH_TIMEOUT_SECONDS"
            :locked="isLocked('webpush_timeout_seconds')"
          >
            <m3e-form-field hide-subscript="never" variant="outlined">
              <label slot="label" for="admin-webpush-timeout">Web Push timeout (seconds)</label>
              <input
                id="admin-webpush-timeout"
                v-model.number="form.webpush_timeout_seconds"
                :disabled="saving || generating || isLocked('webpush_timeout_seconds')"
                min="1"
                step="0.5"
                type="number"
              >
              <span slot="hint">
                HTTP request timeout when delivering notifications to browser push services.
              </span>
            </m3e-form-field>
          </EnvOverrideTooltip>
        </div>

        <EnvOverrideTooltip env-var="VAPID_PUBLIC_KEY" :locked="isLocked('vapid_public_key')">
          <m3e-form-field class="full-width" hide-subscript="never" variant="outlined">
            <label slot="label" for="admin-vapid-public">VAPID public key</label>
            <input
              id="admin-vapid-public"
              v-model.trim="form.vapid_public_key"
              :disabled="saving || generating || isLocked('vapid_public_key')"
              type="text"
            >
          </m3e-form-field>
        </EnvOverrideTooltip>

        <div class="secret-field-block">
          <EnvOverrideTooltip env-var="VAPID_PRIVATE_KEY" :locked="isLocked('vapid_private_key')">
            <m3e-form-field class="full-width" hide-subscript="never" variant="outlined">
              <label slot="label" for="admin-vapid-private">VAPID private key</label>
              <input
                id="admin-vapid-private"
                v-model="vapidPrivateInput"
                autocomplete="off"
                :disabled="saving || generating || isLocked('vapid_private_key')"
                :placeholder="privateKeyPlaceholder"
                :type="showPrivateKey ? 'text' : 'password'"
                @input="handlePrivateKeyInput"
              >
              <m3e-icon-button
                slot="suffix"
                :aria-label="showPrivateKey ? 'Hide private key' : 'Show private key'"
                type="button"
                @click="showPrivateKey = !showPrivateKey"
              >
                <m3e-icon :name="showPrivateKey ? 'visibility_off' : 'visibility'" />
              </m3e-icon-button>
            </m3e-form-field>
          </EnvOverrideTooltip>
          <div class="secret-meta-row">
            <span
              class="status-pill"
              :class="{
                'status-pill--ok': settings.vapid_private_key_set && !clearVapidPrivateKey,
                'status-pill--warn': clearVapidPrivateKey,
              }"
            >
              {{
                clearVapidPrivateKey
                  ? 'Will be cleared on save'
                  : settings.vapid_private_key_set
                    ? 'Private key configured'
                    : 'No private key saved'
              }}
            </span>
            <m3e-button
              v-if="settings.vapid_private_key_set && !isLocked('vapid_private_key')"
              :disabled="saving || generating"
              type="button"
              variant="text"
              @click="toggleClearPrivateKey"
            >
              {{ clearVapidPrivateKey ? 'Keep saved key' : 'Clear saved key' }}
            </m3e-button>
          </div>
        </div>

        <m3e-callout v-if="errorMessage" variant="error">
          <m3e-icon slot="icon" name="error" />
          {{ errorMessage }}
        </m3e-callout>

        <div class="tab-actions">
          <m3e-button
            :disabled="saving || generating || allLocked"
            type="button"
            variant="text"
            @click="emit('reset', 'webpush')"
          >
            <m3e-icon slot="icon" name="restart_alt" />
            Reset to defaults
          </m3e-button>
          <div class="tab-actions-end">
            <m3e-button
              :disabled="saving || generating || allLocked"
              type="submit"
              variant="filled"
            >
              <m3e-icon slot="icon" name="save" />
              {{ saving ? 'Saving…' : 'Save changes' }}
            </m3e-button>
          </div>
        </div>
      </form>
    </m3e-card>

    <m3e-dialog
      ref="rotateDialogRef"
      alert
      class="rotate-vapid-dialog"
      :disable-close="generating"
    >
      <span slot="header" class="dialog-title">
        <m3e-icon class="dialog-title-icon" name="warning" optical-size="36" />
        <span>Regenerate VAPID keys?</span>
      </span>

      <div class="dialog-body">
        <p class="dialog-message">
          Replacing the existing VAPID key pair will invalidate
          <strong>{{ pushSubscriptionCount }}</strong>
          registered browser push subscription(s) and remove them from the database. Users will need
          to re-enable push notifications on their browsers.
        </p>
      </div>

      <div slot="actions" class="dialog-actions">
        <m3e-button :disabled="generating" variant="text" @click="closeRotateDialog">
          Cancel
        </m3e-button>
        <m3e-button
          class="button-danger"
          :disabled="generating"
          variant="filled"
          @click="runGenerateVapidKeys"
        >
          {{ generating ? 'Generating…' : 'Regenerate & clear subscriptions' }}
        </m3e-button>
      </div>
    </m3e-dialog>
  </div>
</template>

<script setup lang="ts">
import type { M3eDialogElement } from '@m3e/web/dialog'
import type { M3eSwitchElement } from '@m3e/web/switch'
import type {
  AdminSettingsResponse,
  AdminSettingsUpdate,
  SettingsSection,
  WebPushSettings,
} from '@/types/admin'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, reactive, ref, watch } from 'vue'
import EnvOverrideTooltip from '@/components/admin/EnvOverrideTooltip.vue'
import { adminService } from '@/services/admin'

const WEBPUSH_KEYS = [
  'webpush_enabled',
  'vapid_public_key',
  'vapid_private_key',
  'vapid_subject',
  'webpush_timeout_seconds',
  'prerace_notification_minutes',
] as const

const props = defineProps<{
  settings: WebPushSettings
  envOverrides: string[]
  pushSubscriptionCount: number
}>()

const emit = defineEmits<{
  updated: [settings: AdminSettingsResponse]
  reset: [section: SettingsSection]
}>()

const rotateDialogRef = ref<M3eDialogElement | null>(null)
const form = reactive({
  webpush_enabled: props.settings.webpush_enabled,
  vapid_public_key: props.settings.vapid_public_key,
  vapid_subject: props.settings.vapid_subject,
  webpush_timeout_seconds: props.settings.webpush_timeout_seconds,
  prerace_notification_minutes: props.settings.prerace_notification_minutes,
})

const vapidPrivateInput = ref('')
const clearVapidPrivateKey = ref(false)
const showPrivateKey = ref(false)
const saving = ref(false)
const generating = ref(false)
const errorMessage = ref('')

watch(
  () => props.settings,
  (next) => {
    form.webpush_enabled = next.webpush_enabled
    form.vapid_public_key = next.vapid_public_key
    form.vapid_subject = next.vapid_subject
    form.webpush_timeout_seconds = next.webpush_timeout_seconds
    form.prerace_notification_minutes = next.prerace_notification_minutes
    vapidPrivateInput.value = ''
    clearVapidPrivateKey.value = false
    errorMessage.value = ''
  },
  { deep: true },
)

function isLocked(key: string): boolean {
  return props.envOverrides.includes(key)
}

const allLocked = computed(() => WEBPUSH_KEYS.every((key) => isLocked(key)))
const vapidKeysLocked = computed(
  () => isLocked('vapid_public_key') || isLocked('vapid_private_key'),
)
const hasExistingVapidKeys = computed(
  () => Boolean(props.settings.vapid_public_key.trim()) || props.settings.vapid_private_key_set,
)
const privateKeyPlaceholder = computed(() =>
  props.settings.vapid_private_key_set
    ? 'Leave blank to keep saved private key'
    : 'Enter VAPID private key',
)

function handleWebPushEnabledChange(event: Event): void {
  const target = event.target as M3eSwitchElement | null
  if (!target) return
  form.webpush_enabled = Boolean(target.checked)
}

function handlePrivateKeyInput(): void {
  if (vapidPrivateInput.value !== '') {
    clearVapidPrivateKey.value = false
  }
}

function toggleClearPrivateKey(): void {
  clearVapidPrivateKey.value = !clearVapidPrivateKey.value
  if (clearVapidPrivateKey.value) {
    vapidPrivateInput.value = ''
  }
}

function handleGenerateClick(): void {
  if (vapidKeysLocked.value || generating.value) return
  if (hasExistingVapidKeys.value) {
    void rotateDialogRef.value?.show()
    return
  }
  void runGenerateVapidKeys()
}

function closeRotateDialog(): void {
  if (generating.value) return
  void rotateDialogRef.value?.hide('cancel')
}

async function runGenerateVapidKeys(): Promise<void> {
  if (generating.value || vapidKeysLocked.value) return
  generating.value = true
  errorMessage.value = ''
  try {
    const res = await adminService.generateVapidKeys()
    emit('updated', res.settings)
    await rotateDialogRef.value?.hide('generated')
    const message =
      res.cleared_subscriptions > 0
        ? `Generated new VAPID keys and cleared ${res.cleared_subscriptions} push subscription(s)`
        : 'Generated new VAPID key pair'
    M3eSnackbar.open(message, { duration: 4000 })
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Failed to generate VAPID keys'
    await rotateDialogRef.value?.hide('error')
  } finally {
    generating.value = false
  }
}

async function handleSave(): Promise<void> {
  if (saving.value || allLocked.value) return
  saving.value = true
  errorMessage.value = ''

  const payload: AdminSettingsUpdate = {}
  if (!isLocked('webpush_enabled')) payload.webpush_enabled = form.webpush_enabled
  if (!isLocked('vapid_public_key')) payload.vapid_public_key = form.vapid_public_key
  if (!isLocked('vapid_subject')) payload.vapid_subject = form.vapid_subject
  if (!isLocked('webpush_timeout_seconds')) {
    payload.webpush_timeout_seconds = Number(form.webpush_timeout_seconds)
  }
  if (!isLocked('prerace_notification_minutes')) {
    payload.prerace_notification_minutes = Number(form.prerace_notification_minutes)
  }
  if (!isLocked('vapid_private_key')) {
    if (clearVapidPrivateKey.value) {
      payload.clear_vapid_private_key = true
    } else if (vapidPrivateInput.value !== '') {
      payload.vapid_private_key = vapidPrivateInput.value
    }
  }

  try {
    const updated = await adminService.updateSettings(payload)
    emit('updated', updated)
    M3eSnackbar.open('Web Push settings saved', { duration: 3500 })
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to save Web Push settings'
  } finally {
    saving.value = false
  }
}
</script>

<style scoped src="./admin-shared.css"></style>
<style scoped>
.vapid-banner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  padding: 0.75rem 1rem;
  border-radius: var(--md-sys-shape-corner-medium);
  background-color: var(--md-sys-color-surface-container);
}

.vapid-banner-text {
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
  min-width: 0;
}

.rotate-vapid-dialog {
  --m3e-dialog-min-width: min(28rem, 92vw);
  --m3e-dialog-max-width: min(28rem, 92vw);
}

.dialog-title {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
}

.dialog-title-icon {
  font-size: 1.75rem;
  color: var(--md-sys-color-error);
}

.dialog-body {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.dialog-message {
  margin: 0;
  color: var(--md-sys-color-on-surface-variant);
  line-height: 1.5;
}

.dialog-actions {
  display: flex;
  gap: 0.5rem;
}
</style>
