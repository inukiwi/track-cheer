<template>
  <div class="tab-panel-stack">
    <m3e-card variant="outlined">
      <form slot="content" class="card-section" @submit.prevent="handleSave">
        <div class="section-heading">
          <m3e-heading level="2" size="medium" variant="title">
            Telemetry, Cheers &amp; Upload Limits
          </m3e-heading>
          <p class="section-subtitle">
            Control activity retention, telemetry batch limits, cheer constraints, and GPX upload sizes.
          </p>
        </div>

        <h3 class="subsection-title">Telemetry &amp; Practice</h3>
        <div class="field-grid">
          <EnvOverrideTooltip
            env-var="TELEMETRY_TIMEOUT_SECONDS"
            :locked="isLocked('telemetry_timeout_seconds')"
          >
            <m3e-form-field hide-subscript="never" variant="outlined">
              <label slot="label" for="admin-telemetry-timeout">Telemetry timeout (seconds)</label>
              <input
                id="admin-telemetry-timeout"
                v-model.number="form.telemetry_timeout_seconds"
                :disabled="saving || isLocked('telemetry_timeout_seconds')"
                min="10"
                type="number"
              >
              <span slot="hint">
                Auto-finish active sessions after no telemetry has been received for this period (must be at least 10s).
              </span>
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip
            env-var="PRACTICE_SESSION_RETENTION_HOURS"
            :locked="isLocked('practice_session_retention_hours')"
          >
            <m3e-form-field hide-subscript="never" variant="outlined">
              <label slot="label" for="admin-practice-retention">
                Practice retention (hours)
              </label>
              <input
                id="admin-practice-retention"
                v-model.number="form.practice_session_retention_hours"
                :disabled="saving || isLocked('practice_session_retention_hours')"
                max="720"
                min="1"
                type="number"
              >
              <span slot="hint">
                How long practice sessions and their telemetry are kept before automatic cleanup
                (1–720 hours).
              </span>
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip
            env-var="MAX_TELEMETRY_BATCH_SIZE"
            :locked="isLocked('max_telemetry_batch_size')"
          >
            <m3e-form-field hide-subscript="never" variant="outlined">
              <label slot="label" for="admin-max-batch">Max telemetry batch size</label>
              <input
                id="admin-max-batch"
                v-model.number="form.max_telemetry_batch_size"
                :disabled="saving || isLocked('max_telemetry_batch_size')"
                min="1"
                type="number"
              >
              <span slot="hint">
                Maximum GPS or heart-rate points accepted in a single telemetry upload request.
              </span>
            </m3e-form-field>
          </EnvOverrideTooltip>
        </div>

        <m3e-divider />

        <h3 class="subsection-title">Cheers</h3>
        <div class="field-grid">
          <EnvOverrideTooltip
            env-var="CHEER_TEXT_MAX_LENGTH"
            :locked="isLocked('cheer_text_max_length')"
          >
            <m3e-form-field hide-subscript="never" variant="outlined">
              <label slot="label" for="admin-cheer-text-len">Max cheer text length</label>
              <input
                id="admin-cheer-text-len"
                v-model.number="form.cheer_text_max_length"
                :disabled="saving || isLocked('cheer_text_max_length')"
                min="1"
                type="number"
              >
              <span slot="hint">
                Maximum character count allowed for written cheer messages.
              </span>
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip
            env-var="CHEER_AUDIO_MAX_DURATION_SECONDS"
            :locked="isLocked('cheer_audio_max_duration_seconds')"
          >
            <m3e-form-field hide-subscript="never" variant="outlined">
              <label slot="label" for="admin-cheer-audio-sec">
                Max audio duration (seconds)
              </label>
              <input
                id="admin-cheer-audio-sec"
                v-model.number="form.cheer_audio_max_duration_seconds"
                :disabled="saving || isLocked('cheer_audio_max_duration_seconds')"
                min="1"
                step="0.5"
                type="number"
              >
              <span slot="hint">
                Maximum recording length for voice cheers; enforced in the browser and on upload.
              </span>
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip
            env-var="CHEER_AUDIO_MAX_FILE_SIZE_BYTES"
            :locked="isLocked('cheer_audio_max_file_size_bytes')"
          >
            <m3e-form-field hide-subscript="never" variant="outlined">
              <label slot="label" for="admin-cheer-audio-bytes">
                Max audio file size (bytes)
              </label>
              <input
                id="admin-cheer-audio-bytes"
                v-model.number="form.cheer_audio_max_file_size_bytes"
                :disabled="saving || isLocked('cheer_audio_max_file_size_bytes')"
                min="1024"
                step="1024"
                type="number"
              >
              <span slot="hint">
                Maximum uploaded voice cheer file size ({{
                  formatFileSize(Number(form.cheer_audio_max_file_size_bytes) || 0)
                }}, min 1 KB).
              </span>
            </m3e-form-field>
          </EnvOverrideTooltip>
        </div>

        <m3e-divider />

        <h3 class="subsection-title">GPX Courses</h3>
        <div class="field-grid">
          <EnvOverrideTooltip
            env-var="GPX_MAX_FILE_SIZE_BYTES"
            :locked="isLocked('gpx_max_file_size_bytes')"
          >
            <m3e-form-field hide-subscript="never" variant="outlined">
              <label slot="label" for="admin-gpx-bytes">Max GPX file size (bytes)</label>
              <input
                id="admin-gpx-bytes"
                v-model.number="form.gpx_max_file_size_bytes"
                :disabled="saving || isLocked('gpx_max_file_size_bytes')"
                min="1024"
                step="1024"
                type="number"
              >
              <span slot="hint">
                Maximum size for uploaded .gpx route files ({{
                  formatFileSize(Number(form.gpx_max_file_size_bytes) || 0)
                }}, min 1 KB).
              </span>
            </m3e-form-field>
          </EnvOverrideTooltip>

          <EnvOverrideTooltip env-var="GPX_MAX_POINTS" :locked="isLocked('gpx_max_points')">
            <m3e-form-field hide-subscript="never" variant="outlined">
              <label slot="label" for="admin-gpx-points">Max GPX track points</label>
              <input
                id="admin-gpx-points"
                v-model.number="form.gpx_max_points"
                :disabled="saving || isLocked('gpx_max_points')"
                min="100"
                step="100"
                type="number"
              >
              <span slot="hint">
                Maximum track points parsed from a single GPX file (min 100) to bound server memory
                usage.
              </span>
            </m3e-form-field>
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
            @click="emit('reset', 'limits')"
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
import type {
  AdminSettingsResponse,
  AdminSettingsUpdate,
  LimitsSettings,
  SettingsSection,
} from '@/types/admin'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, reactive, ref, watch } from 'vue'
import EnvOverrideTooltip from '@/components/admin/EnvOverrideTooltip.vue'
import { adminService } from '@/services/admin'
import { formatFileSize } from '@/utils/gpx'

const LIMIT_KEYS = [
  'telemetry_timeout_seconds',
  'practice_session_retention_hours',
  'max_telemetry_batch_size',
  'cheer_text_max_length',
  'cheer_audio_max_duration_seconds',
  'cheer_audio_max_file_size_bytes',
  'gpx_max_file_size_bytes',
  'gpx_max_points',
] as const

const props = defineProps<{
  settings: LimitsSettings
  envOverrides: string[]
}>()

const emit = defineEmits<{
  updated: [settings: AdminSettingsResponse]
  reset: [section: SettingsSection]
}>()

const form = reactive<LimitsSettings>({ ...props.settings })
const saving = ref(false)
const errorMessage = ref('')

watch(
  () => props.settings,
  (next) => {
    Object.assign(form, next)
    errorMessage.value = ''
  },
  { deep: true },
)

function isLocked(key: string): boolean {
  return props.envOverrides.includes(key)
}

function formatSecondsHint(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return '0s'
  const rounded = Math.round(seconds)
  if (rounded < 60) return `${rounded}s`
  if (rounded >= 3600 && rounded % 3600 === 0) {
    const hrs = rounded / 3600
    return hrs === 1 ? '1 hr' : `${hrs} hrs`
  }
  const mins = Math.floor(rounded / 60)
  const rem = rounded % 60
  return rem === 0 ? `${mins} min` : `${mins}m ${rem}s`
}

const allLocked = computed(() => LIMIT_KEYS.every((key) => isLocked(key)))

async function handleSave(): Promise<void> {
  if (saving.value || allLocked.value) return
  saving.value = true
  errorMessage.value = ''

  const payload: AdminSettingsUpdate = {}
  for (const key of LIMIT_KEYS) {
    if (!isLocked(key)) {
      payload[key] = Number(form[key])
    }
  }

  try {
    const updated = await adminService.updateSettings(payload)
    emit('updated', updated)
    M3eSnackbar.open('Limit settings saved', { duration: 3500 })
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to save limit settings'
  } finally {
    saving.value = false
  }
}
</script>

<style scoped src="./admin-shared.css"></style>
