<template>
  <div class="cheer-audio-player">
    <audio
      ref="audioRef"
      preload="metadata"
      :src="src"
      @durationchange="syncDuration"
      @ended="handleEnded"
      @error="handleError"
      @loadedmetadata="syncDuration"
      @pause="handlePause"
      @play="handlePlay"
      @timeupdate="handleTimeUpdate"
    />

    <m3e-icon-button
      variant="filled"
      :aria-label="isPlaying ? 'Pause voice cheer' : 'Play voice cheer'"
      :disabled="disabled || hasError"
      :shape="isPlaying ? 'square' : 'rounded'"
      @click="togglePlay"
    >
      <m3e-icon filled :name="isPlaying ? 'pause' : 'play_arrow'" />
    </m3e-icon-button>

    <m3e-seekbar
      ref="seekbarRef"
      class="player-seekbar"
      variant="wavy"
      labelled
      aria-label="Voice cheer playback position"
      :aria-valuetext="seekbarValueText"
      :disabled="disabled || hasError || effectiveDuration <= 0"
      :max="effectiveDuration"
      :min="0"
      :playing="isPlaying"
      :step="0"
      :value="currentTime"
      @change="handleSeekChange"
      @input="handleSeekInput"
      @pointercancel="handleSeekCancel"
    />

    <m3e-icon-button
      variant="standard"
      :aria-label="isMuted ? 'Unmute voice cheer' : 'Mute voice cheer'"
      :aria-pressed="isMuted"
      :disabled="disabled || hasError"
      @click="toggleMute"
    >
      <m3e-icon :name="isMuted ? 'volume_off' : 'volume_up'" />
    </m3e-icon-button>

    <div class="player-times">
      <span>{{ formattedCurrent }}</span>
      <span>{{ formattedTotal }}</span>
    </div>

    <p v-if="hasError" class="player-error" role="alert">
      Unable to play audio preview.
    </p>
  </div>
</template>

<script setup lang="ts">
import type { M3eSeekbarElement } from '@m3e/web/seekbar'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = withDefaults(
  defineProps<{
    src: string
    durationSeconds?: number
    disabled?: boolean
  }>(),
  {
    durationSeconds: 0,
    disabled: false,
  },
)

const audioRef = ref<HTMLAudioElement | null>(null)
const seekbarRef = ref<M3eSeekbarElement | null>(null)

const isPlaying = ref(false)
const isMuted = ref(false)
const hasError = ref(false)
const currentTime = ref(0)
const mediaDuration = ref<number | null>(null)

let rafId: number | null = null

const effectiveDuration = computed(() => {
  if (mediaDuration.value !== null && Number.isFinite(mediaDuration.value) && mediaDuration.value > 0) {
    return mediaDuration.value
  }
  return Number.isFinite(props.durationSeconds) && props.durationSeconds > 0 ? props.durationSeconds : 0
})

function formatClockSeconds(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds))
  const minutes = Math.floor(safe / 60)
  const seconds = safe % 60
  return `${minutes}:${seconds.toString().padStart(2, '0')}`
}

function formatSeekLabel(value: number): string {
  return formatClockSeconds(value)
}

const formattedTotal = computed(() => {
  if (effectiveDuration.value <= 0) return '0:00'
  return formatClockSeconds(Math.max(1, Math.round(effectiveDuration.value)))
})

const formattedCurrent = computed(() => {
  if (effectiveDuration.value > 0 && currentTime.value >= effectiveDuration.value - 0.05) {
    return formattedTotal.value
  }
  return formatClockSeconds(currentTime.value)
})

const seekbarValueText = computed(() => `${formattedCurrent.value} / ${formattedTotal.value}`)

function stopProgressLoop(): void {
  if (rafId !== null) {
    cancelAnimationFrame(rafId)
    rafId = null
  }
}

function startProgressLoop(): void {
  stopProgressLoop()
  const tick = () => {
    const audio = audioRef.value
    if (!audio || audio.paused || audio.ended) {
      rafId = null
      return
    }
    if (!seekbarRef.value?.seeking) {
      currentTime.value = audio.currentTime
    }
    rafId = requestAnimationFrame(tick)
  }
  rafId = requestAnimationFrame(tick)
}

function syncDuration(): void {
  const audio = audioRef.value
  if (!audio) return
  if (Number.isFinite(audio.duration) && audio.duration > 0) {
    mediaDuration.value = audio.duration
  }
}

function handlePlay(): void {
  isPlaying.value = true
  hasError.value = false
  startProgressLoop()
}

function handlePause(): void {
  isPlaying.value = false
  stopProgressLoop()
  if (audioRef.value && !seekbarRef.value?.seeking) {
    currentTime.value = audioRef.value.currentTime
  }
}

function handleEnded(): void {
  isPlaying.value = false
  stopProgressLoop()
  currentTime.value = effectiveDuration.value
}

function handleTimeUpdate(): void {
  const audio = audioRef.value
  if (!audio || seekbarRef.value?.seeking) return
  currentTime.value = audio.currentTime
}

function handleError(): void {
  isPlaying.value = false
  stopProgressLoop()
  hasError.value = true
}

async function togglePlay(): Promise<void> {
  const audio = audioRef.value
  if (!audio || props.disabled || hasError.value) return

  if (!audio.paused && !audio.ended) {
    audio.pause()
    return
  }

  if (audio.ended || (effectiveDuration.value > 0 && currentTime.value >= effectiveDuration.value - 0.05)) {
    audio.currentTime = 0
    currentTime.value = 0
  }

  try {
    await audio.play()
  } catch {
    isPlaying.value = false
    stopProgressLoop()
  }
}

function toggleMute(): void {
  const audio = audioRef.value
  if (!audio || props.disabled || hasError.value) return
  const nextMuted = !isMuted.value
  audio.muted = nextMuted
  isMuted.value = nextMuted
}

function handleSeekInput(event: Event): void {
  const seekbar = event.currentTarget as M3eSeekbarElement | null
  if (!seekbar) return
  currentTime.value = seekbar.value
}

function handleSeekChange(event: Event): void {
  const seekbar = event.currentTarget as M3eSeekbarElement | null
  const audio = audioRef.value
  if (!seekbar || !audio) return
  const clamped = Math.max(0, Math.min(effectiveDuration.value, seekbar.value))
  currentTime.value = clamped
  audio.currentTime = clamped
}

function handleSeekCancel(): void {
  currentTime.value = audioRef.value?.currentTime ?? 0
}

onMounted(() => {
  if (seekbarRef.value) {
    seekbarRef.value.displayWith = formatSeekLabel
  }
  if (audioRef.value) {
    audioRef.value.muted = isMuted.value
  }
})

watch(
  () => props.src,
  () => {
    stopProgressLoop()
    const audio = audioRef.value
    if (audio) {
      audio.pause()
      audio.muted = isMuted.value
    }
    isPlaying.value = false
    hasError.value = false
    currentTime.value = 0
    mediaDuration.value = null
  },
)

watch(
  () => props.disabled,
  (isDisabled) => {
    if (isDisabled && audioRef.value && !audioRef.value.paused) {
      audioRef.value.pause()
    }
  },
)

onBeforeUnmount(() => {
  stopProgressLoop()
  audioRef.value?.pause()
})
</script>

<style scoped>
.cheer-audio-player {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  column-gap: 0.5rem;
  padding: 0.625rem 0.75rem;
  border-radius: var(--md-sys-shape-corner-large);
  background-color: var(--md-sys-color-surface-container-low);
}

.player-seekbar {
  width: 100%;
  --m3e-seekbar-min-width: 0;
}

.player-times {
  grid-column: 2;
  display: flex;
  justify-content: space-between;
  margin-top: -0.5rem;
  font-variant-numeric: tabular-nums;
  font-size: var(--md-sys-typescale-label-small-font-size);
  line-height: var(--md-sys-typescale-label-small-line-height);
  color: var(--md-sys-color-on-surface-variant);
}

.player-error {
  grid-column: 1 / -1;
  margin: 0.25rem 0 0;
  font-size: var(--md-sys-typescale-body-small-font-size);
  color: var(--md-sys-color-error);
}
</style>
