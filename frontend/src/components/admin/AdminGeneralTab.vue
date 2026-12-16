<template>
  <div class="tab-panel-stack">
    <m3e-card variant="outlined">
      <form slot="content" class="card-section" @submit.prevent="handleSave">
        <div class="section-heading">
          <m3e-heading level="2" size="medium" variant="title">General</m3e-heading>
          <p class="section-subtitle">
            Core site URL and account registration settings.
          </p>
        </div>

        <EnvOverrideTooltip env-var="APP_BASE_URL" :locked="isLocked('app_base_url')">
          <m3e-form-field class="full-width" variant="outlined">
            <label slot="label" for="admin-app-base-url">Application base URL</label>
            <input
              id="admin-app-base-url"
              v-model.trim="appBaseUrl"
              :disabled="saving || isLocked('app_base_url')"
              placeholder="https://track.example.com"
              type="url"
            >
            <span slot="hint">
              Used in verification emails, password resets, and race alert links
            </span>
          </m3e-form-field>
        </EnvOverrideTooltip>

        <m3e-divider />

        <div class="switch-row">
          <div class="switch-text">
            <span class="switch-label">Allow new user registration</span>
            <span class="switch-support">
              When disabled, only existing users can sign in.
            </span>
          </div>
          <EnvOverrideTooltip
            :block="false"
            env-var="ALLOW_REGISTRATION"
            :locked="isLocked('allow_registration')"
            position="before"
          >
            <m3e-switch
              aria-label="Allow new user registration"
              :checked="allowRegistration"
              :disabled="saving || isLocked('allow_registration')"
              icons="selected"
              @change="handleAllowRegistrationChange"
            />
          </EnvOverrideTooltip>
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
            @click="emit('reset', 'general')"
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
import type { M3eSwitchElement } from '@m3e/web/switch'
import type {
  AdminSettingsResponse,
  AdminSettingsUpdate,
  GeneralSettings,
  SettingsSection,
} from '@/types/admin'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, ref, watch } from 'vue'
import EnvOverrideTooltip from '@/components/admin/EnvOverrideTooltip.vue'
import { adminService } from '@/services/admin'

const props = defineProps<{
  settings: GeneralSettings
  envOverrides: string[]
}>()

const emit = defineEmits<{
  updated: [settings: AdminSettingsResponse]
  reset: [section: SettingsSection]
}>()

const appBaseUrl = ref(props.settings.app_base_url)
const allowRegistration = ref(props.settings.allow_registration)
const saving = ref(false)
const errorMessage = ref('')

watch(
  () => props.settings,
  (next) => {
    appBaseUrl.value = next.app_base_url
    allowRegistration.value = next.allow_registration
    errorMessage.value = ''
  },
  { deep: true },
)

function isLocked(key: string): boolean {
  return props.envOverrides.includes(key)
}

const allLocked = computed(
  () => isLocked('app_base_url') && isLocked('allow_registration'),
)

function handleAllowRegistrationChange(event: Event): void {
  const target = event.target as M3eSwitchElement | null
  if (!target) return
  allowRegistration.value = Boolean(target.checked)
}

async function handleSave(): Promise<void> {
  if (saving.value || allLocked.value) return
  saving.value = true
  errorMessage.value = ''

  const payload: AdminSettingsUpdate = {}
  if (!isLocked('app_base_url')) {
    payload.app_base_url = appBaseUrl.value
  }
  if (!isLocked('allow_registration')) {
    payload.allow_registration = allowRegistration.value
  }

  try {
    const updated = await adminService.updateSettings(payload)
    emit('updated', updated)
    M3eSnackbar.open('General settings saved', { duration: 3500 })
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to save general settings'
  } finally {
    saving.value = false
  }
}
</script>

<style scoped src="./admin-shared.css"></style>
