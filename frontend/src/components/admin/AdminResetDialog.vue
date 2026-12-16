<template>
  <m3e-dialog
    ref="dialogRef"
    alert
    class="admin-confirm-dialog"
    :disable-close="busy"
    @closed="handleClosed"
  >
    <span slot="header" class="dialog-title">
      <m3e-icon class="dialog-title-icon" name="restart_alt" optical-size="36" />
      <span>Reset {{ sectionLabel }} settings?</span>
    </span>

    <div class="dialog-body">
      <p class="dialog-message">
        All dashboard-managed settings in <strong>{{ sectionLabel }}</strong> will revert to their
        built-in defaults. Any environment-overridden settings will remain unchanged.
      </p>

      <m3e-callout v-if="errorMessage" variant="error">
        <m3e-icon slot="icon" name="error" />
        {{ errorMessage }}
      </m3e-callout>
    </div>

    <div slot="actions" class="dialog-actions">
      <m3e-button :disabled="busy" variant="text" @click="close">Cancel</m3e-button>
      <m3e-button :disabled="busy" variant="filled" @click="confirm">
        {{ busy ? 'Resetting…' : 'Reset to defaults' }}
      </m3e-button>
    </div>
  </m3e-dialog>
</template>

<script setup lang="ts">
import type { M3eDialogElement } from '@m3e/web/dialog'
import type { AdminSettingsResponse, SettingsSection } from '@/types/admin'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, ref } from 'vue'
import { adminService } from '@/services/admin'

const SECTION_LABELS: Record<SettingsSection, string> = {
  general: 'General',
  email: 'Email',
  webpush: 'Web Push',
  limits: 'Limits',
}

const emit = defineEmits<{
  reset: [settings: AdminSettingsResponse]
}>()

const dialogRef = ref<M3eDialogElement | null>(null)
const targetSection = ref<SettingsSection>('general')
const busy = ref(false)
const errorMessage = ref('')

const sectionLabel = computed(() => SECTION_LABELS[targetSection.value])

async function open(section: SettingsSection): Promise<void> {
  targetSection.value = section
  errorMessage.value = ''
  busy.value = false
  await dialogRef.value?.show()
}

function close(): void {
  if (busy.value) return
  void dialogRef.value?.hide('cancel')
}

function handleClosed(): void {
  errorMessage.value = ''
  busy.value = false
}

async function confirm(): Promise<void> {
  if (busy.value) return
  busy.value = true
  errorMessage.value = ''
  try {
    const updated = await adminService.resetSection(targetSection.value)
    emit('reset', updated)
    await dialogRef.value?.hide('reset')
    M3eSnackbar.open(`${sectionLabel.value} settings reset to defaults`, { duration: 3500 })
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to reset settings'
  } finally {
    busy.value = false
  }
}

defineExpose({ open, close })
</script>

<style scoped>
.admin-confirm-dialog {
  --m3e-dialog-min-width: min(26rem, 92vw);
  --m3e-dialog-max-width: min(26rem, 92vw);
}

.dialog-title {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
}

.dialog-title-icon {
  font-size: 1.75rem;
  color: var(--md-sys-color-primary);
}

.dialog-body {
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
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
