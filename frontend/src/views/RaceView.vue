<template>
  <div v-if="loading" class="state-center">
    <m3e-loading-indicator />
  </div>

  <div v-else-if="errorMessage || !race || !metrics" class="state-center">
    <m3e-card class="error-card" variant="outlined">
      <div slot="content" class="state-card">
        <m3e-icon name="error_outline" />
        <m3e-heading level="1" size="medium" variant="title">Unable to load race</m3e-heading>
        <p class="state-message">{{ errorMessage || 'Race not found' }}</p>
        <div class="state-actions">
          <m3e-button variant="tonal" @click="reloadCurrentRace">Retry</m3e-button>
          <m3e-button v-if="authStore.isAuthenticated" variant="text" @click="goHome">
            Back to races
          </m3e-button>
        </div>
      </div>
    </m3e-card>
  </div>

  <section v-else class="race-view">
    <header class="race-header">
      <div class="race-title-group">
        <m3e-icon-button
          v-if="authStore.isAuthenticated"
          aria-label="Back to races"
          @click="goHome"
        >
          <m3e-icon name="arrow_back" />
        </m3e-icon-button>
        <m3e-heading level="1" size="small" variant="headline">{{ race.name }}</m3e-heading>
        <m3e-assist-chip
          v-if="race.username"
          @click="openOwnerProfile"
        >
          <m3e-icon slot="icon" name="person" />
          {{ raceOwnerLabel }}
        </m3e-assist-chip>
        <m3e-chip v-if="isPractice" variant="outlined">
          <m3e-icon slot="icon" name="bolt" />
          Practice · {{ practiceRetentionHours }}h auto-remove
        </m3e-chip>
        <m3e-chip variant="outlined">
          <m3e-icon slot="icon" :name="statusIcon(race.status, metrics.hasStarted)" />
          {{ formatStatus(race.status, metrics.hasStarted) }}
        </m3e-chip>
        <m3e-chip v-if="scheduledStartLabel" variant="outlined">
          <m3e-icon slot="icon" name="event" />
          {{ scheduledStartLabel }}
        </m3e-chip>
        <SubscriptionControl
          v-if="canSubscribeToOwner && race.username"
          :display-name="raceOwnerLabel"
          :default-scope="isPractice ? 'practice' : 'races'"
          :is-subscribed="ownerSubscription.is_subscribed"
          :subscribe-practice="ownerSubscription.subscribe_practice"
          :subscribe-races="ownerSubscription.subscribe_races"
          :username="race.username"
          @updated="handleOwnerSubscriptionUpdated"
        />
      </div>

      <div v-if="metrics.progressPct !== null" class="race-header-actions">
        <div class="race-progress">
          <span class="race-progress-label">{{ metrics.progressPct }}%</span>
          <m3e-linear-progress-indicator
            class="race-progress-bar"
            :value="metrics.progressPct"
          />
        </div>
      </div>
    </header>

    <div class="kpi-grid">
      <m3e-card variant="filled">
        <div slot="content" class="kpi-card-content">
          <div class="kpi-label">
            <m3e-icon name="favorite" />
            Heart Rate
          </div>
          <div class="kpi-value">
            {{ metrics.currentHeartRate !== null ? `${metrics.currentHeartRate} bpm` : '—' }}
          </div>
          <div class="kpi-subtext">
            {{
              metrics.averageHeartRate !== null
                ? `Avg ${metrics.averageHeartRate} bpm`
                : metrics.currentHeartRate !== null && !metrics.hasStarted
                  ? 'Pre-race'
                  : 'No HR data yet'
            }}
          </div>
        </div>
      </m3e-card>

      <m3e-card variant="filled">
        <div slot="content" class="kpi-card-content">
          <div class="kpi-label">
            <m3e-icon name="route" />
            Distance Covered
          </div>
          <div class="kpi-value">{{ formatDistanceKm(metrics.distanceCoveredKm) }}</div>
          <div class="kpi-subtext">
            {{
              metrics.plannedDistanceKm !== null
                ? `of ${formatDistanceKm(metrics.plannedDistanceKm)}`
                : 'GPS tracked'
            }}
          </div>
        </div>
      </m3e-card>

      <m3e-card variant="filled">
        <div slot="content" class="kpi-card-content">
          <div class="kpi-label">
            <m3e-icon name="speed" />
            Current Pace
          </div>
          <div class="kpi-value">{{ formatPace(metrics.currentPaceSecPerKm) }}</div>
          <div class="kpi-subtext">
            {{
              metrics.averagePaceSecPerKm !== null
                ? `Avg ${formatPace(metrics.averagePaceSecPerKm)}`
                : 'Waiting for movement'
            }}
          </div>
        </div>
      </m3e-card>

      <m3e-card variant="filled">
        <div slot="content" class="kpi-card-content">
          <div class="kpi-label">
            <m3e-icon :name="race.status === 'finished' ? 'flag' : 'timer'" />
            {{ race.status === 'finished' ? 'Finish Time' : 'Projected Finish' }}
          </div>
          <div class="kpi-value">{{ formatDuration(metrics.projectedTotalMs) }}</div>
          <div class="kpi-subtext">{{ projectedFinishSubtitle }}</div>
        </div>
      </m3e-card>
    </div>

    <m3e-card class="map-card" variant="outlined">
      <RaceMap
        :gps-points="gpsPoints"
        :planned-route="race.route"
        :race-start-index="metrics.detectedStartIndex"
        :status="race.status"
      />
    </m3e-card>

    <RaceDetailsDrawer
      :connection-state="connectionState"
      :last-update-ms="lastUpdateMs"
      :metrics="metrics"
      :milestones="milestones"
      :phone-battery-pct="phoneBatteryPct"
      :race="race"
      :wearable-battery-pct="wearableBatteryPct"
    />

    <Teleport defer to="#page-fab">
      <m3e-fab
        id="cheer-fab"
        aria-label="Send a cheer"
        variant="tertiary"
        @click="openCheerDialog"
      >
        <m3e-icon name="campaign" />
      </m3e-fab>
      <m3e-tooltip v-if="isRaceFinished" for="cheer-fab" position="before">
        This race has finished
      </m3e-tooltip>
    </Teleport>

    <CheerDialog
      ref="cheerDialogRef"
      :race-name="race.name"
      :race-uid="race.uid"
    />
  </section>
</template>

<script setup lang="ts">
import type {
  GpsPoint,
  HeartRatePoint,
  Race,
  RaceStatus,
  RaceViewerEvent,
  ViewerConnectionState,
} from '@/types/race'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import CheerDialog from '@/components/CheerDialog.vue'
import RaceDetailsDrawer from '@/components/RaceDetailsDrawer.vue'
import RaceMap from '@/components/RaceMap.vue'
import type { SubscriptionControlState } from '@/components/SubscriptionControl.vue'
import SubscriptionControl from '@/components/SubscriptionControl.vue'
import { raceService } from '@/services/race'
import { userService } from '@/services/user'
import { useAuthStore } from '@/stores/auth'
import { useConfigStore } from '@/stores/config'
import { formatScheduledStart } from '@/utils/race'
import { getUserDisplayName, getUserProfileRoute } from '@/utils/user'
import {
  computeRaceMetrics,
  computeRaceMilestones,
  formatClockTime,
  formatDistanceKm,
  formatDuration,
  formatPace,
  toEpochMs,
} from '@/utils/raceMetrics'
import {
  getLatestRawTimestamp,
  mergeGpsPoints,
  mergeHrPoints,
  sortAndNormalizeTelemetry,
} from '@/utils/telemetry'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const configStore = useConfigStore()

const cheerDialogRef = ref<InstanceType<typeof CheerDialog> | null>(null)
const isPractice = computed(() => race.value?.session_type === 'practice')
const practiceRetentionHours = computed(() => configStore.practiceRetentionHours)
const isRaceFinished = computed(() => race.value?.status === 'finished')
const scheduledStartLabel = computed(() => formatScheduledStart(race.value?.scheduled_start_at))
const isOwnRace = computed(() =>
  Boolean(authStore.user?.uid && race.value?.user_uid && authStore.user.uid === race.value.user_uid),
)
const canSubscribeToOwner = computed(() =>
  Boolean(authStore.isAuthenticated && race.value?.username && !isOwnRace.value && ownerSubscriptionLoaded.value),
)
const ownerSubscriptionLoaded = ref(false)
const ownerSubscription = ref<SubscriptionControlState>({
  is_subscribed: false,
  subscribe_races: false,
  subscribe_practice: false,
})

function handleOwnerSubscriptionUpdated(next: SubscriptionControlState): void {
  ownerSubscription.value = next
}

onMounted(() => {
  void configStore.loadConfig().catch(() => {})
})
const raceOwnerLabel = computed(() => {
  if (!race.value?.username) return ''
  return getUserDisplayName({
    username: race.value.username,
    display_name: race.value.user_display_name ?? null,
  })
})

function openOwnerProfile(): void {
  if (!race.value?.username) return
  void router.push(getUserProfileRoute(race.value.username))
}

function openCheerDialog(): void {
  if (!race.value || isRaceFinished.value) return
  cheerDialogRef.value?.open()
}

const race = ref<Race | null>(null)
const gpsPoints = shallowRef<GpsPoint[]>([])
const hrPoints = shallowRef<HeartRatePoint[]>([])
const lastUpdateMs = ref<number | null>(null)
const wearableBatteryPct = ref<number | null>(null)
const phoneBatteryPct = ref<number | null>(null)
const connectionState = ref<ViewerConnectionState>('disconnected')
const loading = ref(true)
const errorMessage = ref('')

type RaceRouteTarget =
  | { kind: 'slug'; username: string; slug: string }
  | { kind: 'uid'; uid: string }

let loadSequence = 0
let viewerConnection: { close: () => void } | null = null
let prefetchedRace: Race | null = null

const currentRouteTarget = computed<RaceRouteTarget | null>(() => {
  if (route.name === 'race') {
    const username = typeof route.params.username === 'string' ? route.params.username : ''
    const slug = typeof route.params.slug === 'string' ? route.params.slug : ''
    return { kind: 'slug', username, slug }
  }
  if (route.name === 'race-by-uid') {
    const uid = typeof route.params.uid === 'string' ? route.params.uid : ''
    return { kind: 'uid', uid }
  }
  return null
})

const metrics = computed(() =>
  race.value ? computeRaceMetrics(race.value, gpsPoints.value, hrPoints.value) : null,
)

const milestones = computed(() =>
  race.value && metrics.value ? computeRaceMilestones(race.value, gpsPoints.value, metrics.value) : [],
)

const projectedFinishSubtitle = computed(() => {
  if (!race.value || !metrics.value) return ''
  if (race.value.status === 'finished') {
    return metrics.value.projectedFinishAtMs !== null
      ? `Finished at ${formatClockTime(metrics.value.projectedFinishAtMs)}`
      : 'Completed'
  }
  if (!metrics.value.hasStarted) {
    return metrics.value.plannedDistanceKm === null ? 'Needs GPX route' : 'Waiting for start'
  }
  if (metrics.value.projectedFinishAtMs !== null) {
    return `ETA ${formatClockTime(metrics.value.projectedFinishAtMs)}`
  }
  if (metrics.value.plannedDistanceKm === null) {
    return 'Needs GPX route'
  }
  return 'Waiting for pace'
})

function closeActiveConnection(): void {
  viewerConnection?.close()
  viewerConnection = null
}

function resolveInitialLastUpdate(
  raceData: Race,
  gps: GpsPoint[],
  hr: HeartRatePoint[],
): number | null {
  if (raceData.last_telemetry_at) {
    const parsed = Date.parse(raceData.last_telemetry_at)
    if (Number.isFinite(parsed)) return parsed
  }
  const latestGps = gps.length > 0 ? toEpochMs(gps[gps.length - 1]![0]) : null
  const latestHr = hr.length > 0 ? toEpochMs(hr[hr.length - 1]![0]) : null
  if (latestGps !== null && latestHr !== null) return Math.max(latestGps, latestHr)
  return latestGps ?? latestHr
}

function handleViewerEvent(event: RaceViewerEvent): void {
  switch (event.type) {
    case 'status':
      if (race.value) {
        race.value = { ...race.value, status: event.status }
      }
      break
    case 'gps_batch': {
      if (event.points.length === 0) return
      gpsPoints.value = mergeGpsPoints(gpsPoints.value, event.points)
      lastUpdateMs.value = Date.now()
      break
    }
    case 'hr_batch': {
      if (event.points.length === 0) return
      hrPoints.value = mergeHrPoints(hrPoints.value, event.points)
      lastUpdateMs.value = Date.now()
      break
    }
    case 'battery':
      if (event.wearable_battery_pct !== null) {
        wearableBatteryPct.value = event.wearable_battery_pct
      }
      if (event.phone_battery_pct !== null) {
        phoneBatteryPct.value = event.phone_battery_pct
      }
      lastUpdateMs.value = event.timestamp !== null ? toEpochMs(event.timestamp) : Date.now()
      break
  }
}

async function resyncTelemetry(uid: string, seq: number): Promise<void> {
  try {
    const sinceGpsTs = getLatestRawTimestamp(gpsPoints.value)
    const sinceHrTs = getLatestRawTimestamp(hrPoints.value)
    const [raceData, telemetry] = await Promise.all([
      raceService.getRace(uid),
      raceService.getRaceTelemetry(uid, { sinceGpsTs, sinceHrTs }),
    ])
    if (seq !== loadSequence) return

    let mergedGps = mergeGpsPoints(gpsPoints.value, telemetry.gps_data)
    let mergedHr = mergeHrPoints(hrPoints.value, telemetry.hr_data)
    let latestBatterySource = telemetry

    if (
      mergedGps.length < telemetry.total_gps_count ||
      mergedHr.length < telemetry.total_hr_count
    ) {
      const fullTelemetry = await raceService.getRaceTelemetry(uid)
      if (seq !== loadSequence) return
      const normalized = sortAndNormalizeTelemetry(fullTelemetry.gps_data, fullTelemetry.hr_data)
      mergedGps = mergeGpsPoints(normalized.gps, gpsPoints.value)
      mergedHr = mergeHrPoints(normalized.hr, hrPoints.value)
      latestBatterySource = fullTelemetry
    }

    race.value = raceData
    gpsPoints.value = mergedGps
    hrPoints.value = mergedHr
    wearableBatteryPct.value =
      latestBatterySource.wearable_battery_pct ?? raceData.wearable_battery_pct ?? null
    phoneBatteryPct.value =
      latestBatterySource.phone_battery_pct ?? raceData.phone_battery_pct ?? null
    lastUpdateMs.value = resolveInitialLastUpdate(raceData, mergedGps, mergedHr)
  } catch {
    // Keep existing buffered telemetry if background resync fails
  }
}

async function loadRace(target: RaceRouteTarget): Promise<void> {
  const seq = ++loadSequence
  closeActiveConnection()

  loading.value = true
  errorMessage.value = ''
  race.value = null
  ownerSubscriptionLoaded.value = false
  ownerSubscription.value = { is_subscribed: false, subscribe_races: false, subscribe_practice: false }
  gpsPoints.value = []
  hrPoints.value = []
  lastUpdateMs.value = null
  wearableBatteryPct.value = null
  phoneBatteryPct.value = null

  let redirecting = false

  try {
    let raceData: Race
    if (target.kind === 'uid') {
      if (!target.uid) {
        errorMessage.value = 'Invalid race link'
        return
      }
      raceData = await raceService.getRace(target.uid)
      if (seq !== loadSequence) return

      if (raceData.username && raceData.slug) {
        prefetchedRace = raceData
        redirecting = true
        await router.replace({
          name: 'race',
          params: {
            username: raceData.username.toLowerCase(),
            slug: raceData.slug.toLowerCase(),
          },
          query: route.query,
          hash: route.hash,
        })
        return
      }
    } else {
      if (!target.username || !target.slug) {
        errorMessage.value = 'Invalid race link'
        return
      }
      if (
        prefetchedRace &&
        prefetchedRace.username?.toLowerCase() === target.username.trim().toLowerCase() &&
        prefetchedRace.slug.toLowerCase() === target.slug.trim().toLowerCase()
      ) {
        raceData = prefetchedRace
        prefetchedRace = null
      } else {
        raceData = await raceService.getRaceByUsernameAndSlug(target.username, target.slug)
      }
      if (seq !== loadSequence) return

      if (raceData.username && raceData.slug) {
        const canonicalUsername = raceData.username.toLowerCase()
        const canonicalSlug = raceData.slug.toLowerCase()
        if (target.username !== canonicalUsername || target.slug !== canonicalSlug) {
          prefetchedRace = raceData
          redirecting = true
          await router.replace({
            name: 'race',
            params: { username: canonicalUsername, slug: canonicalSlug },
            query: route.query,
            hash: route.hash,
          })
          return
        }
      }
    }

    const raceUid = raceData.uid
    let initialSnapshotLoaded = false
    const bufferedEvents: RaceViewerEvent[] = []

    viewerConnection = raceService.connectRaceViewer(raceUid, {
      onEvent: (event) => {
        if (seq !== loadSequence) return
        if (!initialSnapshotLoaded) {
          bufferedEvents.push(event)
          return
        }
        handleViewerEvent(event)
      },
      onStateChange: (state) => {
        if (seq === loadSequence) {
          connectionState.value = state
        }
      },
      onReconnect: () => {
        if (seq === loadSequence && initialSnapshotLoaded) {
          void resyncTelemetry(raceUid, seq)
        }
      },
    })

    const telemetry = await raceService.getRaceTelemetry(raceUid)
    if (seq !== loadSequence) return

    if (
      authStore.isAuthenticated &&
      raceData.username &&
      raceData.user_uid !== authStore.user?.uid
    ) {
      void userService
        .getPublicProfile(raceData.username, true)
        .then((profileData) => {
          if (seq !== loadSequence) return
          ownerSubscription.value = {
            is_subscribed: profileData.is_subscribed,
            subscribe_races: profileData.subscribe_races,
            subscribe_practice: profileData.subscribe_practice,
          }
          ownerSubscriptionLoaded.value = true
        })
        .catch(() => {})
    }

    const { gps, hr } = sortAndNormalizeTelemetry(telemetry.gps_data, telemetry.hr_data)
    race.value = raceData
    gpsPoints.value = gps
    hrPoints.value = hr
    wearableBatteryPct.value =
      telemetry.wearable_battery_pct ?? raceData.wearable_battery_pct ?? null
    phoneBatteryPct.value = telemetry.phone_battery_pct ?? raceData.phone_battery_pct ?? null
    lastUpdateMs.value = resolveInitialLastUpdate(raceData, gps, hr)
    initialSnapshotLoaded = true

    for (const event of bufferedEvents) {
      handleViewerEvent(event)
    }
    bufferedEvents.length = 0
  } catch (err) {
    if (seq !== loadSequence) return
    closeActiveConnection()
    prefetchedRace = null
    errorMessage.value = err instanceof Error ? err.message : 'Unable to load race'
  } finally {
    if (seq === loadSequence && !redirecting) {
      loading.value = false
    }
  }
}

watch(
  () => {
    const target = currentRouteTarget.value
    if (!target) return ''
    return target.kind === 'slug'
      ? `slug:${target.username}:${target.slug}`
      : `uid:${target.uid}`
  },
  () => {
    const target = currentRouteTarget.value
    if (!target) {
      closeActiveConnection()
      loading.value = false
      errorMessage.value = 'Invalid race link'
      return
    }
    void loadRace(target)
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  loadSequence += 1
  prefetchedRace = null
  closeActiveConnection()
})

function reloadCurrentRace(): void {
  const target = currentRouteTarget.value
  if (target) {
    prefetchedRace = null
    void loadRace(target)
  }
}

function goHome(): void {
  void router.push('/')
}

function statusIcon(status: RaceStatus, hasStarted: boolean): string {
  switch (status) {
    case 'active':
      return hasStarted ? 'directions_run' : 'schedule'
    case 'finished':
      return 'flag'
    case 'inactive':
    default:
      return 'schedule'
  }
}

function formatStatus(status: RaceStatus, hasStarted: boolean): string {
  switch (status) {
    case 'active':
      return hasStarted ? 'Live' : 'Waiting for start'
    case 'finished':
      return 'Finished'
    case 'inactive':
    default:
      return 'Upcoming'
  }
}
</script>

<style scoped>
.state-center {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  padding-block: 3rem;
}

.error-card {
  width: 100%;
  max-width: 28rem;
}

.state-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 0.75rem;
  padding-block: 1.5rem;
}

.state-message {
  margin: 0;
  color: var(--md-sys-color-on-surface-variant);
}

.state-actions {
  display: flex;
  gap: 0.5rem;
  margin-top: 0.25rem;
}

.race-view {
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
  flex: 1;
  min-height: 0;
}

.race-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
}

.race-title-group {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.625rem;
}

.race-header-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.75rem;
}

.race-progress {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  min-width: 10rem;
}

.race-progress-label {
  font-size: var(--md-sys-typescale-label-medium-font-size);
  color: var(--md-sys-color-on-surface-variant);
  font-weight: 500;
}

.race-progress-bar {
  width: 8rem;
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0.75rem;
}

.kpi-card-content {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
}

.kpi-label {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-label-medium-font-size);
}

.kpi-value {
  font-family: 'Bebas Neue', 'Roboto Variable', system-ui, sans-serif;
  text-box-trim: trim-both;
  text-box-edge: cap alphabetic;
  font-size: 1.75rem;
  line-height: 1.1;
  letter-spacing: 0.02em;
}

.kpi-subtext {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-small-font-size);
}

.map-card {
  display: grid;
  grid-template-rows: minmax(0, 1fr);
  flex: 1;
  min-height: 22rem;
}

@media (max-width: 899.98px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 767.98px) {
  .race-header-actions {
    display: none;
  }

  .map-card {
    min-height: 18rem;
  }
}
</style>
