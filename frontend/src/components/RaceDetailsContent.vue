<template>
  <div class="details-cards">
    <m3e-card class="panel-card" variant="outlined">
      <div slot="content" class="summary-grid">
        <template v-if="scheduledStartLabel">
          <div class="summary-stat summary-stat--wide">
            <div class="summary-label">
              <m3e-icon name="event" />
              Scheduled start
            </div>
            <div class="summary-value">{{ scheduledStartLabel }}</div>
            <div v-if="scheduledStartSubtext" class="summary-subtext">
              {{ scheduledStartSubtext }}
            </div>
          </div>

          <m3e-divider class="summary-divider" />
        </template>

        <div class="summary-stat">
          <div class="summary-label">
            <m3e-icon name="update" />
            Last update
          </div>
          <div class="summary-value">{{ formatRelativeTime(lastUpdateMs, nowMs) }}</div>
          <div class="summary-subtext">
            {{ lastUpdateMs !== null ? formatClockTime(lastUpdateMs, true) : 'Waiting for telemetry' }}
          </div>
        </div>

        <div class="summary-stat">
          <div class="summary-label">
            <m3e-icon name="schedule" />
            Elapsed
          </div>
          <div class="summary-value">
            {{ metrics.elapsedMs !== null ? formatDuration(metrics.elapsedMs) : '—' }}
          </div>
          <div class="summary-subtext">
            {{
              race.status === 'finished'
                ? 'Final duration'
                : metrics.hasStarted
                  ? 'Race clock'
                  : 'Waiting for start'
            }}
          </div>
        </div>
      </div>
    </m3e-card>

    <m3e-card class="panel-card" variant="outlined">
      <div slot="content" class="card-section">
        <m3e-heading level="3" size="medium" variant="title">Device Battery</m3e-heading>

        <div v-if="hasBatteryData" class="battery-list">
          <div v-if="wearableBatteryPct !== null" class="battery-row">
            <div class="battery-row-header">
              <span class="battery-label">
                <m3e-icon name="watch" />
                Wearable
              </span>
              <span class="battery-pct">{{ wearableBatteryPct }}%</span>
            </div>
            <m3e-linear-progress-indicator
              :class="{ 'battery-low': wearableBatteryPct <= 20 }"
              :value="wearableBatteryPct"
            />
          </div>

          <div v-if="phoneBatteryPct !== null" class="battery-row">
            <div class="battery-row-header">
              <span class="battery-label">
                <m3e-icon name="smartphone" />
                Phone
              </span>
              <span class="battery-pct">{{ phoneBatteryPct }}%</span>
            </div>
            <m3e-linear-progress-indicator
              :class="{ 'battery-low': phoneBatteryPct <= 20 }"
              :value="phoneBatteryPct"
            />
          </div>
        </div>

        <p v-else class="muted-empty">Battery data not yet reported.</p>
      </div>
    </m3e-card>

    <m3e-card class="panel-card" variant="outlined">
      <div slot="content" class="card-section">
        <div class="card-section-header">
          <m3e-heading level="3" size="medium" variant="title">Milestones</m3e-heading>
          <span v-if="milestones.length > 0" class="milestone-counter">
            {{ reachedCount }} / {{ milestones.length }}
          </span>
        </div>

        <m3e-list v-if="milestones.length > 0" class="milestone-list">
          <template v-for="(milestone, index) in milestones" :key="milestone.id">
            <m3e-list-item>
              <m3e-icon
                slot="leading"
                :class="milestoneIconClass(milestone)"
                :name="milestoneIcon(milestone)"
              />
              {{ milestone.label }}
              <span slot="supporting-text">
                {{ formatMilestoneSubtitle(milestone) }}
              </span>
              <span slot="trailing" class="trailing-value">
                {{ formatDistanceKm(milestone.distanceKm) }}
              </span>
            </m3e-list-item>
            <m3e-divider v-if="index < milestones.length - 1" inset />
          </template>
        </m3e-list>

        <p v-else class="muted-empty">
          Milestones will appear once a GPX route or GPS data is available.
        </p>
      </div>
    </m3e-card>
  </div>
</template>

<script setup lang="ts">
import type { Race, RaceMetrics, RaceMilestone } from '@/types/race'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { formatCountdown, formatScheduledStart, parseScheduledStart } from '@/utils/race'
import {
  formatClockTime,
  formatDistanceKm,
  formatDuration,
  formatPace,
  formatRelativeTime,
} from '@/utils/raceMetrics'

const props = defineProps<{
  race: Race
  metrics: RaceMetrics
  milestones: RaceMilestone[]
  lastUpdateMs: number | null
  wearableBatteryPct: number | null
  phoneBatteryPct: number | null
}>()

const nowMs = ref(Date.now())
let tickerId: number | null = null

onMounted(() => {
  tickerId = window.setInterval(() => {
    nowMs.value = Date.now()
  }, 5_000)
})

onBeforeUnmount(() => {
  if (tickerId !== null) {
    window.clearInterval(tickerId)
    tickerId = null
  }
})

const hasBatteryData = computed(
  () => props.wearableBatteryPct !== null || props.phoneBatteryPct !== null,
)

const scheduledStartDate = computed(() => parseScheduledStart(props.race.scheduled_start_at))
const scheduledStartLabel = computed(() => formatScheduledStart(props.race.scheduled_start_at))
const scheduledStartSubtext = computed(() => {
  if (!scheduledStartDate.value) return ''
  if (props.race.status !== 'finished' && !props.metrics.hasStarted) {
    const countdown = formatCountdown(scheduledStartDate.value.getTime(), nowMs.value)
    if (countdown === 'Starting soon') return 'Starting soon'
    if (countdown) return `Starts ${countdown}`
    return 'Start time passed'
  }
  return 'Scheduled start'
})

const reachedCount = computed(
  () => props.milestones.filter((milestone) => milestone.status === 'reached').length,
)

function milestoneIcon(milestone: RaceMilestone): string {
  if (milestone.status === 'reached') {
    return milestone.kind === 'finish' ? 'flag' : 'check_circle'
  }
  return milestone.kind === 'finish' ? 'outlined_flag' : 'radio_button_unchecked'
}

function milestoneIconClass(milestone: RaceMilestone): string {
  return milestone.status === 'reached' ? 'milestone-icon-reached' : 'milestone-icon-upcoming'
}

function formatMilestoneSubtitle(milestone: RaceMilestone): string {
  if (milestone.status === 'reached') {
    if (milestone.kind === 'start') {
      return milestone.clockTimeMs !== null
        ? `Started at ${formatClockTime(milestone.clockTimeMs)}`
        : 'Started'
    }
    const parts: string[] = []
    if (milestone.elapsedMs !== null) {
      parts.push(formatDuration(milestone.elapsedMs))
    }
    if (milestone.splitPaceSecPerKm !== null) {
      parts.push(formatPace(milestone.splitPaceSecPerKm))
    }
    if (milestone.clockTimeMs !== null) {
      parts.push(formatClockTime(milestone.clockTimeMs))
    }
    return parts.join(' · ') || 'Reached'
  }

  if (milestone.elapsedMs !== null && milestone.clockTimeMs !== null) {
    return `Est. ${formatDuration(milestone.elapsedMs)} · ETA ${formatClockTime(milestone.clockTimeMs)}`
  }
  if (milestone.kind === 'start' && scheduledStartLabel.value) {
    return `Scheduled ${scheduledStartLabel.value}`
  }
  return 'Upcoming'
}
</script>

<style scoped>
.details-cards {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.panel-card {
  --m3e-outlined-card-container-color: var(--md-sys-color-surface-container-lowest);
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.75rem;
}

.summary-stat {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.summary-stat--wide,
.summary-divider {
  grid-column: 1 / -1;
}

.summary-label {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-label-medium-font-size);
}

.summary-value {
  font-size: var(--md-sys-typescale-title-medium-font-size);
  font-weight: 500;
}

.summary-subtext {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-small-font-size);
}

.card-section {
  display: flex;
  flex-direction: column;
  gap: 0.625rem;
}

.card-section m3e-heading {
  font-family: 'Roboto Variable', system-ui, sans-serif;
  text-box-trim: none;
  text-box-edge: auto;
}

.card-section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}

.milestone-counter {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-label-medium-font-size);
  font-weight: 500;
}

.milestone-list {
  margin-inline: -0.75rem;
}

.trailing-value {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-label-medium-font-size);
  white-space: nowrap;
}

.battery-list {
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
}

.battery-row {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
}

.battery-row-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}

.battery-label {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  font-size: var(--md-sys-typescale-body-medium-font-size);
}

.battery-pct {
  font-size: var(--md-sys-typescale-label-large-font-size);
  font-weight: 500;
}

.battery-low {
  --m3e-progress-indicator-color: var(--md-sys-color-error);
}

.muted-empty {
  margin: 0;
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-medium-font-size);
}

.milestone-icon-reached {
  color: var(--md-sys-color-primary);
}

.milestone-icon-upcoming {
  color: var(--md-sys-color-on-surface-variant);
}
</style>
