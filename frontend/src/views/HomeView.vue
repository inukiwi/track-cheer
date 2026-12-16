<template>
  <section>
    <div class="section-header">
      <m3e-heading level="1" size="small" variant="headline">Races</m3e-heading>
      <m3e-button variant="tonal" @click="openCreatePracticeDialog">
        <m3e-icon slot="icon" name="bolt" />
        Start practice
      </m3e-button>
    </div>

    <div v-if="loading" class="state-center">
      <m3e-loading-indicator />
    </div>

    <m3e-card v-else-if="errorMessage" variant="outlined">
      <div slot="content" class="state-card">
        <p class="state-message">{{ errorMessage }}</p>
        <m3e-button variant="tonal" @click="loadRaces">Retry</m3e-button>
      </div>
    </m3e-card>

    <template v-else>
      <section v-if="practiceSessions.length > 0" class="practice-section">
        <div class="subsection-header">
          <m3e-heading level="2" size="medium" variant="title">Practice Sessions</m3e-heading>
          <span class="subsection-hint">
            Auto-removed after {{ configStore.practiceRetentionHours }}h inactive
          </span>
        </div>

        <m3e-card variant="outlined">
          <m3e-action-list class="race-list">
            <template v-for="(session, index) in practiceSessions" :key="session.uid">
              <div class="race-row">
                <m3e-list-action class="race-row-action" @click="openRace(session)">
                  <m3e-icon slot="leading" :name="statusIcon(session.status)" />
                  {{ session.name }}
                  <span v-if="formatRaceMeta(session)" slot="supporting-text">
                    {{ formatRaceMeta(session) }}
                  </span>
                  <m3e-chip slot="trailing">{{ formatStatus(session.status) }}</m3e-chip>
                </m3e-list-action>

                <div class="race-row-menu">
                  <m3e-icon-button :aria-label="`Options for ${session.name}`">
                    <m3e-icon name="more_vert" />
                    <m3e-menu-trigger :for="raceMenuId(session.uid)" />
                  </m3e-icon-button>
                </div>
              </div>
              <m3e-divider v-if="index < practiceSessions.length - 1" inset />
            </template>
          </m3e-action-list>
        </m3e-card>
      </section>

      <m3e-card v-if="plannedRaces.length === 0" variant="outlined">
        <div slot="content" class="state-card">
          <m3e-icon name="directions_run" />
          <m3e-heading level="2" size="medium" variant="title">No races yet</m3e-heading>
          <p class="state-message">Create your first race to start tracking and sharing live progress.</p>
          <m3e-button variant="filled" @click="openCreateDialog">
            <m3e-icon slot="icon" name="add" />
            Create race
          </m3e-button>
        </div>
      </m3e-card>

      <m3e-card v-else variant="outlined">
        <m3e-action-list class="race-list">
          <template v-for="(race, index) in plannedRaces" :key="race.uid">
            <div class="race-row">
              <m3e-list-action class="race-row-action" @click="openRace(race)">
                <m3e-icon slot="leading" :name="statusIcon(race.status)" />
                {{ race.name }}
                <span v-if="formatRaceMeta(race)" slot="supporting-text">
                  {{ formatRaceMeta(race) }}
                </span>
                <m3e-chip slot="trailing">{{ formatStatus(race.status) }}</m3e-chip>
              </m3e-list-action>

              <div class="race-row-menu">
                <m3e-icon-button :aria-label="`Options for ${race.name}`">
                  <m3e-icon name="more_vert" />
                  <m3e-menu-trigger :for="raceMenuId(race.uid)" />
                </m3e-icon-button>
              </div>
            </div>
            <m3e-divider v-if="index < plannedRaces.length - 1" inset />
          </template>
        </m3e-action-list>
      </m3e-card>
    </template>

    <template v-for="race in races" :key="`menu-${race.uid}`">
      <m3e-menu :id="raceMenuId(race.uid)" position-x="before">
        <m3e-menu-item @click="openEditDialog(race)">
          <m3e-icon slot="icon" name="edit" />
          Edit
        </m3e-menu-item>
        <m3e-menu-item class="menu-item-danger" @click="openDeleteDialog(race)">
          <m3e-icon slot="icon" name="delete" />
          Delete
        </m3e-menu-item>
      </m3e-menu>
    </template>

    <Teleport defer to="#page-fab">
      <m3e-fab
        id="new-race-fab"
        aria-label="Create new race"
        variant="primary"
        @click="openCreateDialog"
      >
        <m3e-icon name="add" />
      </m3e-fab>
      <m3e-tooltip for="new-race-fab" position="before">New race</m3e-tooltip>
    </Teleport>

    <RaceFormDialog ref="raceFormDialogRef" @saved="handleRaceSaved" />
    <DeleteRaceDialog ref="deleteRaceDialogRef" @deleted="handleRaceDeleted" />
  </section>
</template>

<script setup lang="ts">
import type { Race, RaceStatus } from '@/types/race'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import DeleteRaceDialog from '@/components/DeleteRaceDialog.vue'
import RaceFormDialog from '@/components/RaceFormDialog.vue'
import { raceService } from '@/services/race'
import { useAuthStore } from '@/stores/auth'
import { useConfigStore } from '@/stores/config'
import { formatScheduledStart, getRaceRoute } from '@/utils/race'

const router = useRouter()
const authStore = useAuthStore()
const configStore = useConfigStore()
const races = ref<Race[]>([])
const loading = ref(true)
const errorMessage = ref('')
const raceFormDialogRef = ref<InstanceType<typeof RaceFormDialog> | null>(null)
const deleteRaceDialogRef = ref<InstanceType<typeof DeleteRaceDialog> | null>(null)

const practiceSessions = computed(() =>
  races.value.filter((item) => item.session_type === 'practice'),
)
const plannedRaces = computed(() =>
  races.value.filter((item) => item.session_type !== 'practice'),
)

onMounted(() => {
  void configStore.loadConfig().catch(() => {})
  void loadRaces()
})

function raceMenuId(uid: string): string {
  return `race-menu-${uid}`
}

function openCreateDialog(): void {
  void raceFormDialogRef.value?.openCreate()
}

function openCreatePracticeDialog(): void {
  void raceFormDialogRef.value?.openCreatePractice()
}

function openEditDialog(race: Race): void {
  void raceFormDialogRef.value?.openEdit(race)
}

function openDeleteDialog(race: Race): void {
  void deleteRaceDialogRef.value?.open(race)
}

function handleRaceSaved(savedRace: Race, mode: 'create' | 'edit'): void {
  const existingIndex = races.value.findIndex((item) => item.uid === savedRace.uid)
  if (existingIndex >= 0) {
    races.value = races.value.map((item) => (item.uid === savedRace.uid ? savedRace : item))
  } else {
    races.value = [savedRace, ...races.value]
  }

  if (mode === 'create') {
    const label = savedRace.session_type === 'practice' ? 'Practice session started' : 'Race created'
    M3eSnackbar.open(label, 'Open', {
      duration: 4000,
      actionCallback: () => openRace(savedRace),
    })
  } else {
    const label = savedRace.session_type === 'practice' ? 'Practice session updated' : 'Race updated'
    M3eSnackbar.open(label, { duration: 3500 })
  }
}

function handleRaceDeleted(raceUid: string): void {
  races.value = races.value.filter((item) => item.uid !== raceUid)
}

function openRace(race: Race): void {
  void router.push(getRaceRoute(race, authStore.user?.username))
}

async function loadRaces(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  try {
    races.value = await raceService.listRaces()
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to load races'
  } finally {
    loading.value = false
  }
}

function statusIcon(status: RaceStatus): string {
  switch (status) {
    case 'active':
      return 'directions_run'
    case 'finished':
      return 'flag'
    case 'inactive':
    default:
      return 'schedule'
  }
}

function formatStatus(status: RaceStatus): string {
  switch (status) {
    case 'active':
      return 'Live'
    case 'finished':
      return 'Finished'
    case 'inactive':
    default:
      return 'Upcoming'
  }
}

function formatRaceMeta(race: Race): string {
  const parts: string[] = []
  const scheduled = formatScheduledStart(race.scheduled_start_at)
  if (scheduled) {
    parts.push(scheduled)
  }
  const distanceKm = raceService.calculateRouteDistanceKm(race.route)
  if (distanceKm !== null) {
    parts.push(`${distanceKm} km`)
  }
  return parts.join(' · ')
}
</script>

<style scoped>
.section-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 1rem;
}

.practice-section {
  display: flex;
  flex-direction: column;
  gap: 0.625rem;
  margin-bottom: 1.5rem;
}

.subsection-header {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 0.5rem;
}

.subsection-hint {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-small-font-size);
}

.state-center {
  display: flex;
  justify-content: center;
  padding-block: 3rem;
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

.race-list {
  overflow: visible;
}

.race-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  width: 100%;
}

.race-row-action {
  min-width: 0;
  --m3e-list-item-trailing-space: 0.5rem;
}

.race-row-menu {
  display: flex;
  align-items: center;
  padding-inline-end: 0.5rem;
}

.menu-item-danger {
  --m3e-menu-item-color: var(--md-sys-color-error);
}
</style>
