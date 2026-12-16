<template>
  <m3e-dialog
    ref="dialogRef"
    alert
    class="delete-race-dialog"
    :disable-close="deleting"
    @closed="handleClosed"
  >
    <span slot="header" class="dialog-title">
      <m3e-icon class="dialog-title-icon" name="delete" optical-size="36" />
      <span>{{ isPractice ? 'Delete practice session?' : 'Delete race?' }}</span>
    </span>

    <div class="dialog-body">
      <p class="dialog-message">
        Delete <strong>{{ targetRace?.name || (isPractice ? 'this practice session' : 'this race') }}</strong>? This permanently removes the {{ isPractice ? 'practice session' : 'race' }}, its recorded telemetry, and all cheer messages.
      </p>

      <m3e-callout v-if="errorMessage" variant="error">
        <m3e-icon slot="icon" name="error" />
        {{ errorMessage }}
      </m3e-callout>
    </div>

    <div slot="actions" class="dialog-actions">
      <m3e-button :disabled="deleting" variant="text" @click="close">
        Cancel
      </m3e-button>
      <m3e-button
        class="delete-confirm-button"
        :disabled="deleting"
        variant="filled"
        @click="confirmDelete"
      >
        <m3e-icon slot="icon" name="delete" />
        {{ deleting ? 'Deleting…' : 'Delete' }}
      </m3e-button>
    </div>
  </m3e-dialog>
</template>

<script setup lang="ts">
import type { M3eDialogElement } from '@m3e/web/dialog'
import type { Race } from '@/types/race'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, ref } from 'vue'
import { raceService } from '@/services/race'

const emit = defineEmits<{
  deleted: [raceUid: string]
}>()

const dialogRef = ref<M3eDialogElement | null>(null)
const targetRace = ref<Race | null>(null)
const deleting = ref(false)
const errorMessage = ref('')
const isPractice = computed(() => targetRace.value?.session_type === 'practice')

async function open(race: Race): Promise<void> {
  targetRace.value = race
  errorMessage.value = ''
  deleting.value = false
  await dialogRef.value?.show()
}

function close(): void {
  if (deleting.value) return
  void dialogRef.value?.hide('cancel')
}

function handleClosed(): void {
  targetRace.value = null
  errorMessage.value = ''
  deleting.value = false
}

async function confirmDelete(): Promise<void> {
  const race = targetRace.value
  if (!race || deleting.value) return

  deleting.value = true
  errorMessage.value = ''

  try {
    await raceService.deleteRace(race.uid)
    emit('deleted', race.uid)
    await dialogRef.value?.hide('deleted')
    M3eSnackbar.open(isPractice.value ? 'Practice session deleted' : 'Race deleted', {
      duration: 3500,
    })
  } catch (err) {
    errorMessage.value =
      err instanceof Error
        ? err.message
        : isPractice.value
          ? 'Unable to delete practice session'
          : 'Unable to delete race'
  } finally {
    deleting.value = false
  }
}

defineExpose({ open, close })
</script>

<style scoped>
.delete-race-dialog {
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
}

.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
}

.delete-confirm-button {
  --m3e-filled-button-container-color: var(--md-sys-color-error);
  --m3e-filled-button-label-text-color: var(--md-sys-color-on-error);
  --m3e-filled-button-icon-color: var(--md-sys-color-on-error);
  --m3e-filled-button-hover-label-text-color: var(--md-sys-color-on-error);
  --m3e-filled-button-hover-icon-color: var(--md-sys-color-on-error);
  --m3e-filled-button-hover-state-layer-color: var(--md-sys-color-on-error);
  --m3e-filled-button-focus-label-text-color: var(--md-sys-color-on-error);
  --m3e-filled-button-focus-icon-color: var(--md-sys-color-on-error);
  --m3e-filled-button-focus-state-layer-color: var(--md-sys-color-on-error);
  --m3e-filled-button-pressed-label-text-color: var(--md-sys-color-on-error);
  --m3e-filled-button-pressed-icon-color: var(--md-sys-color-on-error);
  --m3e-filled-button-pressed-state-layer-color: var(--md-sys-color-on-error);
}
</style>
