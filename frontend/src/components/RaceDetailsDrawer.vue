<template>
  <Teleport v-if="isDesktop" defer to="#end-drawer">
    <div class="panel-stack">
      <header class="panel-header">
        <div class="panel-title-row">
          <m3e-heading level="2" size="large" variant="title">Race Details</m3e-heading>
          <m3e-chip variant="outlined">
            <m3e-icon slot="icon" :name="connectionIcon" />
            {{ connectionLabel }}
          </m3e-chip>
        </div>
      </header>

      <RaceDetailsContent
        :last-update-ms="lastUpdateMs"
        :metrics="metrics"
        :milestones="milestones"
        :phone-battery-pct="phoneBatteryPct"
        :race="race"
        :wearable-battery-pct="wearableBatteryPct"
      />
    </div>
  </Teleport>

  <Teleport v-else defer to="#mobile-bottom-sheet">
    <m3e-bottom-sheet
      ref="bottomSheetRef"
      class="race-details-sheet"
      :detents="sheetDetents"
      :detent="0"
      handle
      handle-label="Drag or tap to resize race details"
      :open="!isStartDrawerOpen"
    >
      <div slot="header" class="sheet-header">
        <div class="sheet-title-row">
          <m3e-heading level="2" size="large" variant="title">Race Details</m3e-heading>
          <m3e-chip variant="outlined">
            <m3e-icon slot="icon" :name="connectionIcon" />
            {{ connectionLabel }}
          </m3e-chip>
          <span v-if="milestones.length > 0" class="sheet-milestone-badge">
            {{ reachedCount }}/{{ milestones.length }}
          </span>
        </div>

        <m3e-icon-button
          :aria-label="isSheetExpanded ? 'Collapse race details' : 'Expand race details'"
          @click="toggleSheetDetent"
        >
          <m3e-icon :name="isSheetExpanded ? 'expand_more' : 'expand_less'" />
        </m3e-icon-button>
      </div>

      <div class="sheet-body">
        <RaceDetailsContent
          :last-update-ms="lastUpdateMs"
          :metrics="metrics"
          :milestones="milestones"
          :phone-battery-pct="phoneBatteryPct"
          :race="race"
          :wearable-battery-pct="wearableBatteryPct"
        />
      </div>
    </m3e-bottom-sheet>
  </Teleport>
</template>

<script setup lang="ts">
import type { M3eBottomSheetElement } from '@m3e/web/bottom-sheet'
import type {
  Race,
  RaceMetrics,
  RaceMilestone,
  ViewerConnectionState,
} from '@/types/race'
import { computed, ref, watch } from 'vue'
import RaceDetailsContent from '@/components/RaceDetailsContent.vue'
import { useEndDrawer } from '@/composables/useEndDrawer'

const props = defineProps<{
  race: Race
  metrics: RaceMetrics
  milestones: RaceMilestone[]
  lastUpdateMs: number | null
  wearableBatteryPct: number | null
  phoneBatteryPct: number | null
  connectionState: ViewerConnectionState
}>()

const endDrawer = useEndDrawer()
const isDesktop = computed(() => endDrawer?.isDesktop.value ?? true)
const isStartDrawerOpen = computed(() => endDrawer?.isStartDrawerOpen.value ?? false)

const sheetDetents = ['collapsed', 'half', 'full']

const bottomSheetRef = ref<M3eBottomSheetElement | null>(null)
const isSheetExpanded = ref(false)

watch(bottomSheetRef, (el, _prev, onCleanup) => {
  if (!el) {
    isSheetExpanded.value = false
    return
  }

  const updateExpandedState = (): void => {
    isSheetExpanded.value = el.clientHeight > 180
  }

  const observer = new ResizeObserver(updateExpandedState)
  observer.observe(el)
  updateExpandedState()

  onCleanup(() => {
    observer.disconnect()
    if (el.open) {
      el.hide()
    }
  })
})

function toggleSheetDetent(): void {
  bottomSheetRef.value?.show(isSheetExpanded.value ? 0 : 1)
}

const reachedCount = computed(
  () => props.milestones.filter((milestone) => milestone.status === 'reached').length,
)

const connectionLabel = computed(() => {
  switch (props.connectionState) {
    case 'connected':
      return 'Live'
    case 'connecting':
      return 'Connecting'
    case 'reconnecting':
      return 'Reconnecting'
    case 'disconnected':
    default:
      return 'Offline'
  }
})

const connectionIcon = computed(() => {
  switch (props.connectionState) {
    case 'connected':
      return 'sensors'
    case 'connecting':
    case 'reconnecting':
      return 'sync'
    case 'disconnected':
    default:
      return 'cloud_off'
  }
})
</script>

<style scoped>
.panel-stack {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}

.panel-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.race-details-sheet {
  --m3e-bottom-sheet-container-color: var(--md-sys-color-surface-container-low);
  --m3e-bottom-sheet-peek-height: 2.25rem;
}

.sheet-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}

.sheet-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.sheet-milestone-badge {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-label-medium-font-size);
  font-weight: 500;
}

.sheet-body {
  padding-bottom: 1rem;
}
</style>
