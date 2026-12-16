<template>
  <m3e-dialog
    ref="dialogRef"
    class="cheer-dialog"
    :disable-close="isBusy"
    dismissible
    @closed="handleDialogClosed"
  >
    <span slot="header" class="dialog-title">
      <m3e-icon class="dialog-title-icon" name="campaign" optical-size="36" />
      <span>Send a Cheer</span>
    </span>

    <div class="dialog-body">
      <p v-if="raceName" class="dialog-subtitle">
        Encourage the runner in {{ raceName }} by sending them an audio message!
      </p>

      <div v-if="authenticatedSenderName" class="identity-row">
        <m3e-chip variant="outlined">
          <m3e-icon slot="icon" name="person" />
          Sending as {{ authenticatedSenderName }}
        </m3e-chip>
      </div>

      <m3e-form-field
        v-else
        ref="senderFieldRef"
        class="full-width"
        hide-subscript="always"
        variant="outlined"
      >
        <label slot="label" for="cheer-sender-name">Your name (optional)</label>
        <input
          id="cheer-sender-name"
          v-model="senderName"
          autocomplete="name"
          :disabled="isBusy"
          :maxlength="MAX_SENDER_NAME_LENGTH"
          placeholder="Supporter"
          type="text"
          @input="persistSenderName"
        >
      </m3e-form-field>

      <m3e-segmented-button
        class="mode-selector"
        :disabled="isBusy || recorderState === 'recording'"
        @change="handleModeChange"
      >
        <m3e-button-segment :checked="mode === 'text'" value="text">
          <m3e-icon slot="icon" name="edit_note" />
          Type
        </m3e-button-segment>
        <m3e-button-segment :checked="mode === 'voice'" value="voice">
          <m3e-icon slot="icon" name="mic" />
          Record
        </m3e-button-segment>
      </m3e-segmented-button>

      <div v-if="mode === 'text'" class="mode-panel">
        <m3e-chip-set aria-label="Quick cheer suggestions">
          <m3e-suggestion-chip
            v-for="preset in QUICK_CHEERS"
            :key="preset"
            :disabled="submitting"
            @click="applyPreset(preset)"
          >
            {{ preset }}
          </m3e-suggestion-chip>
        </m3e-chip-set>

        <m3e-form-field ref="messageFieldRef" class="full-width" variant="outlined">
          <label slot="label" for="cheer-message-input">Cheer message</label>
          <textarea
            id="cheer-message-input"
            v-model="textMessage"
            :disabled="submitting"
            :maxlength="maxCheerTextLength"
            placeholder="Keep pushing! You've got this!"
            rows="3"
          />
          <span slot="hint">{{ textMessage.length }} / {{ maxCheerTextLength }}</span>
        </m3e-form-field>
        <m3e-textarea-autosize for="cheer-message-input" :max-rows="5" :min-rows="3" />
      </div>

      <div v-else class="mode-panel">
        <m3e-card class="voice-card" variant="filled">
          <div slot="content" class="voice-panel">
            <template v-if="recorderState === 'inactive'">
              <m3e-callout v-if="!audioSupported" variant="error">
                <m3e-icon slot="icon" name="mic_off" />
                <span slot="label">Voice recording unavailable</span>
                Your browser does not support Opus audio recording. Switch to Type to send a text cheer.
              </m3e-callout>

              <div v-else class="voice-centered">
                <m3e-fab
                  aria-label="Start recording voice cheer"
                  size="large"
                  variant="primary"
                  @click="startRecording"
                >
                  <m3e-icon name="mic" />
                </m3e-fab>
                <p class="voice-hint">Tap to record a voice cheer (max {{ maxAudioDurationSeconds }}s)</p>
              </div>
            </template>

            <div v-else-if="recorderState === 'recording'" class="voice-recording">
              <div class="recording-header">
                <span class="recording-status">
                  <span class="recording-dot" />
                  Recording
                </span>
                <span
                  class="recording-timer"
                  :class="{ 'recording-timer--warning': currentDuration >= warningDurationSeconds }"
                >
                  {{ formatTimer(currentDuration) }} / {{ formatTimer(maxAudioDurationSeconds) }}
                </span>
              </div>

              <m3e-linear-progress-indicator
                :class="{ 'timer-warning': currentDuration >= warningDurationSeconds }"
                :value="Math.min(100, (currentDuration / maxAudioDurationSeconds) * 100)"
                variant="wavy"
              />

              <canvas
                ref="visualizerCanvasRef"
                aria-hidden="true"
                class="visualizer-canvas"
                height="56"
                width="360"
              />

              <div class="voice-controls">
                <m3e-button variant="tonal" @click="cancelRecording">
                  <m3e-icon slot="icon" name="close" />
                  Cancel
                </m3e-button>
                <m3e-button variant="filled" @click="stopRecording">
                  <m3e-icon slot="icon" name="stop" />
                  Stop
                </m3e-button>
              </div>
            </div>

            <div v-else-if="recorderState === 'processing'" class="voice-centered">
              <m3e-loading-indicator />
              <p class="voice-hint">Preparing audio…</p>
            </div>

            <div v-else-if="recorderState === 'ready' && recordedResult" class="voice-ready">
              <CheerAudioPlayer
                :disabled="submitting"
                :duration-seconds="recordedResult.durationSeconds"
                :src="recordedResult.previewUrl"
              />

              <div class="voice-ready-actions">
                <m3e-button :disabled="submitting" variant="tonal" @click="resetRecording">
                  <m3e-icon slot="icon" name="refresh" />
                  Re-record
                </m3e-button>
              </div>
            </div>

            <div v-else-if="recorderState === 'error'" class="voice-error">
              <m3e-callout variant="error">
                <m3e-icon slot="icon" name="mic_off" />
                <span slot="label">Recording failed</span>
                {{ recorderError || 'Could not record audio.' }}
              </m3e-callout>

              <m3e-button variant="tonal" @click="resetRecording">
                <m3e-icon slot="icon" name="refresh" />
                Try again
              </m3e-button>
            </div>
          </div>
        </m3e-card>
      </div>

      <m3e-callout v-if="submitError" variant="error">
        <m3e-icon slot="icon" name="error" />
        {{ submitError }}
      </m3e-callout>
    </div>

    <div slot="actions" class="dialog-actions">
      <m3e-button :disabled="submitting" variant="text" @click="close">
        Cancel
      </m3e-button>
      <m3e-button :disabled="!canSubmit" variant="filled" @click="handleSubmit">
        <m3e-icon slot="icon" name="send" />
        {{ submitting ? 'Sending…' : 'Send cheer' }}
      </m3e-button>
    </div>
  </m3e-dialog>
</template>

<script setup lang="ts">
import type { M3eDialogElement } from '@m3e/web/dialog'
import type { M3eFormFieldElement } from '@m3e/web/form-field'
import type { M3eSegmentedButtonElement } from '@m3e/web/segmented-button'
import type { CheerMessageResponse, CheerMode } from '@/types/cheer'
import type { RecordedAudioResult, RecorderState } from '@/utils/audioRecorder'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import CheerAudioPlayer from '@/components/CheerAudioPlayer.vue'
import { cheerService } from '@/services/cheer'
import { useAuthStore } from '@/stores/auth'
import { useConfigStore } from '@/stores/config'
import {
  DEFAULT_SENDER_NAME,
  MAX_SENDER_NAME_LENGTH,
} from '@/types/cheer'
import {
  AudioCheerRecorder,
  isAudioRecordingSupported,
} from '@/utils/audioRecorder'

const SUPPORTER_NAME_STORAGE_KEY = 'track_cheer_supporter_name'
const QUICK_CHEERS = [
  "You've got this!",
  'Keep pushing!',
  'Looking strong!',
  'Almost there!',
]

const props = defineProps<{
  raceUid: string
  raceName?: string
}>()

const emit = defineEmits<{
  sent: [cheer: CheerMessageResponse]
}>()

const authStore = useAuthStore()
const configStore = useConfigStore()

const maxCheerTextLength = computed(() => configStore.cheerTextMaxLength)
const maxAudioDurationSeconds = computed(() => configStore.cheerAudioMaxDurationSeconds)
const maxAudioFileSizeBytes = computed(() => configStore.cheerAudioMaxFileSizeBytes)
const warningDurationSeconds = computed(() => Math.max(0, maxAudioDurationSeconds.value - 5))

const dialogRef = ref<M3eDialogElement | null>(null)
const senderFieldRef = ref<M3eFormFieldElement | null>(null)
const messageFieldRef = ref<M3eFormFieldElement | null>(null)
const visualizerCanvasRef = ref<HTMLCanvasElement | null>(null)

const mode = ref<CheerMode>('text')
const senderName = ref('')
const textMessage = ref('')
const submitting = ref(false)
const submitError = ref('')

const audioSupported = ref(isAudioRecordingSupported())
const recorderState = ref<RecorderState>('inactive')
const currentDuration = ref(0)
const recordedResult = ref<RecordedAudioResult | null>(null)
const recorderError = ref<string | null>(null)

const recorder = new AudioCheerRecorder()

recorder.onStateChange = (state) => {
  recorderState.value = state
  recorderError.value = recorder.error
}

recorder.onDurationUpdate = (seconds) => {
  currentDuration.value = seconds
}

recorder.onVisualizerData = (data) => {
  drawVisualizer(data)
}

onMounted(() => {
  loadSavedSenderName()
})

onBeforeUnmount(() => {
  recorder.reset()
})

const authenticatedSenderName = computed(() =>
  authStore.isAuthenticated && authStore.displayName
    ? authStore.displayName.slice(0, MAX_SENDER_NAME_LENGTH).trim()
    : '',
)

const effectiveSenderName = computed(
  () => authenticatedSenderName.value || senderName.value.trim() || DEFAULT_SENDER_NAME,
)

const isBusy = computed(() => submitting.value || recorderState.value === 'processing')

const canSubmit = computed(() => {
  if (submitting.value) return false
  if (mode.value === 'text') {
    const trimmed = textMessage.value.trim()
    return trimmed.length > 0 && trimmed.length <= maxCheerTextLength.value
  }
  return recorderState.value === 'ready' && recordedResult.value !== null
})

function loadSavedSenderName(): void {
  try {
    const saved = localStorage.getItem(SUPPORTER_NAME_STORAGE_KEY)
    if (saved) {
      senderName.value = saved.slice(0, MAX_SENDER_NAME_LENGTH)
    }
  } catch {
    // Ignore storage errors in restricted contexts
  }
}

function persistSenderName(): void {
  try {
    const trimmed = senderName.value.trim()
    if (trimmed) {
      localStorage.setItem(SUPPORTER_NAME_STORAGE_KEY, trimmed)
    } else {
      localStorage.removeItem(SUPPORTER_NAME_STORAGE_KEY)
    }
  } catch {
    // Ignore storage errors in restricted contexts
  }
}

async function open(): Promise<void> {
  submitError.value = ''
  audioSupported.value = isAudioRecordingSupported()
  void configStore.loadConfig().catch(() => {})
  if (!authenticatedSenderName.value && !senderName.value) {
    loadSavedSenderName()
  }
  await dialogRef.value?.show()
  await nextTick()
  senderFieldRef.value?.notifyControlStateChange(false)
  messageFieldRef.value?.notifyControlStateChange(false)
}

function close(): void {
  if (submitting.value) return
  void dialogRef.value?.hide('cancel')
}

function handleDialogClosed(): void {
  recorder.reset()
  recordedResult.value = null
  currentDuration.value = 0
  recorderError.value = null
  submitError.value = ''
}

function handleModeChange(event: Event): void {
  const target = event.currentTarget as M3eSegmentedButtonElement | null
  const nextMode = target?.value
  if (nextMode !== 'text' && nextMode !== 'voice') return

  submitError.value = ''
  if (nextMode === 'text' && mode.value === 'voice') {
    recorder.reset()
    recordedResult.value = null
    currentDuration.value = 0
    recorderError.value = null
  }
  mode.value = nextMode
}

async function applyPreset(preset: string): Promise<void> {
  const existing = textMessage.value.trim()
  if (!existing) {
    textMessage.value = preset
  } else {
    const combined = `${existing} ${preset}`
    textMessage.value = combined.length <= maxCheerTextLength.value ? combined : preset
  }
  await nextTick()
  messageFieldRef.value?.notifyControlStateChange(false)
}

async function startRecording(): Promise<void> {
  submitError.value = ''
  recorderError.value = null
  try {
    await recorder.startRecording({
      maxDurationSeconds: maxAudioDurationSeconds.value,
      maxFileSizeBytes: maxAudioFileSizeBytes.value,
    })
  } catch {
    recorderError.value = recorder.error || 'Could not start recording.'
  }
}

async function stopRecording(): Promise<void> {
  const res = await recorder.stopRecording()
  if (res) {
    recordedResult.value = res
  }
}

function cancelRecording(): void {
  recorder.cancelRecording()
  recordedResult.value = null
  currentDuration.value = 0
  recorderError.value = null
}

function resetRecording(): void {
  recorder.reset()
  recordedResult.value = null
  currentDuration.value = 0
  recorderError.value = null
  submitError.value = ''
}

async function handleSubmit(): Promise<void> {
  if (!canSubmit.value) return

  submitting.value = true
  submitError.value = ''

  try {
    let response: CheerMessageResponse
    if (mode.value === 'text') {
      response = await cheerService.sendTextCheer(
        props.raceUid,
        effectiveSenderName.value,
        textMessage.value,
      )
      textMessage.value = ''
      await nextTick()
      messageFieldRef.value?.notifyControlStateChange(false)
    } else if (recordedResult.value) {
      response = await cheerService.sendAudioCheer(
        props.raceUid,
        effectiveSenderName.value,
        recordedResult.value.blob,
      )
      resetRecording()
    } else {
      return
    }

    emit('sent', response)
    await dialogRef.value?.hide('sent')
    M3eSnackbar.open('Cheer sent!', { duration: 3500 })
  } catch (error) {
    submitError.value = error instanceof Error ? error.message : 'Unable to send cheer'
  } finally {
    submitting.value = false
  }
}

function formatTimer(seconds: number): string {
  const clamped = Math.max(0, Math.floor(seconds))
  return `00:${clamped.toString().padStart(2, '0')}`
}

function drawVisualizer(data: Uint8Array): void {
  const canvas = visualizerCanvasRef.value
  if (!canvas) return
  const ctx = canvas.getContext('2d')
  if (!ctx) return

  const styles = getComputedStyle(canvas)
  const barColor =
    currentDuration.value >= warningDurationSeconds.value
      ? styles.getPropertyValue('--md-sys-color-error').trim() || '#ba1a1a'
      : styles.getPropertyValue('--md-sys-color-primary').trim() || '#326941'

  const { width, height } = canvas
  ctx.clearRect(0, 0, width, height)

  const barCount = Math.min(data.length, 24)
  if (barCount === 0) return

  const gap = 4
  const barWidth = Math.max(3, (width - gap * (barCount - 1)) / barCount)
  ctx.fillStyle = barColor

  for (let i = 0; i < barCount; i++) {
    const amplitude = (data[i] ?? 0) / 255
    const barHeight = Math.max(4, amplitude * (height - 8))
    const x = i * (barWidth + gap)
    const y = (height - barHeight) / 2
    ctx.beginPath()
    ctx.roundRect(x, y, barWidth, barHeight, Math.min(4, barWidth / 2))
    ctx.fill()
  }
}

defineExpose({ open, close })
</script>

<style scoped>
.cheer-dialog {
  --m3e-dialog-min-width: min(30rem, 92vw);
  --m3e-dialog-max-width: min(30rem, 92vw);
}

.dialog-title {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
}

.dialog-title-icon {
  font-size: 2rem;
}

.dialog-body {
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
}

.dialog-subtitle {
  margin: 0;
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-medium-font-size);
}

.identity-row {
  display: flex;
  align-items: center;
}

.full-width {
  width: 100%;
}

.mode-selector {
  width: 100%;
}

.mode-panel {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  min-height: 13rem;
}

.voice-card {
  flex: 1;
  display: flex;
  flex-direction: column;
  --m3e-filled-card-container-color: var(--md-sys-color-surface-container-high);
}

.voice-panel {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 0.75rem;
  padding-block: 0.25rem;
}

.voice-centered {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 0.75rem;
  padding-block: 0.5rem;
}

.voice-hint {
  margin: 0;
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-medium-font-size);
}

.voice-recording,
.voice-ready,
.voice-error {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.recording-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}

.recording-status {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  font-weight: 500;
  color: var(--md-sys-color-error);
}

.recording-dot {
  width: 0.625rem;
  height: 0.625rem;
  border-radius: 50%;
  background-color: var(--md-sys-color-error);
  animation: recording-pulse 1s ease-in-out infinite;
}

.recording-timer {
  font-variant-numeric: tabular-nums;
  font-weight: 600;
}

.recording-timer--warning {
  color: var(--md-sys-color-error);
}

.timer-warning {
  --m3e-progress-indicator-color: var(--md-sys-color-error);
}

.visualizer-canvas {
  width: 100%;
  height: 3.5rem;
  padding: 0.5rem 0.75rem;
  border-radius: var(--md-sys-shape-corner-medium);
  background-color: var(--md-sys-color-surface-container-low);
}

.voice-controls {
  display: flex;
  justify-content: center;
  gap: 0.75rem;
}

.voice-ready-actions {
  display: flex;
  justify-content: flex-start;
}

.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
}

@keyframes recording-pulse {
  0%,
  100% {
    opacity: 1;
    transform: scale(1);
  }
  50% {
    opacity: 0.45;
    transform: scale(1.25);
  }
}

@media (prefers-reduced-motion: reduce) {
  .recording-dot {
    animation: none;
  }
}
</style>
