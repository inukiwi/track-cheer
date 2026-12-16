<template>
  <m3e-dialog
    ref="dialogRef"
    class="race-form-dialog"
    :disable-close="submitting"
    dismissible
    @closed="handleDialogClosed"
  >
    <span slot="header" class="dialog-title">
      <m3e-icon
        class="dialog-title-icon"
        :name="dialogHeaderIcon"
        optical-size="36"
      />
      <span>{{ dialogHeaderTitle }}</span>
    </span>

    <div class="dialog-body">
      <m3e-stepper
        ref="stepperRef"
        class="race-stepper"
        :linear="mode === 'create'"
        orientation="auto"
        @change="handleStepperChange"
      >
        <m3e-step editable for="race-step-details">
          Details
          <span slot="edit-icon" class="step-badge-icon"><m3e-icon name="edit" optical-size="20" /></span>
          <span slot="done-icon" class="step-badge-icon"><m3e-icon name="check" optical-size="20" /></span>
          <span slot="error-icon" class="step-badge-icon"><m3e-icon name="warning" optical-size="20" /></span>
          <span v-if="detailsStepError" slot="error">{{ detailsStepError }}</span>
        </m3e-step>
        <m3e-step editable for="race-step-route" optional>
          Route
          <span slot="edit-icon" class="step-badge-icon"><m3e-icon name="edit" optical-size="20" /></span>
          <span slot="done-icon" class="step-badge-icon"><m3e-icon name="check" optical-size="20" /></span>
        </m3e-step>
        <m3e-step for="race-step-review">
          Review
          <span slot="done-icon" class="step-badge-icon"><m3e-icon name="check" optical-size="20" /></span>
        </m3e-step>

        <m3e-step-panel id="race-step-details">
          <form ref="detailsFormRef" class="step-form" @submit.prevent="handleNext">
            <m3e-form-field
              ref="nameFieldRef"
              class="full-width"
              :error="Boolean(nameError)"
              variant="outlined"
            >
              <label slot="label" for="race-name-input">
                {{ isPractice ? 'Session name (optional)' : 'Race name' }}
              </label>
              <input
                id="race-name-input"
                v-model="name"
                :disabled="submitting"
                :maxlength="MAX_RACE_NAME_LENGTH"
                :pattern="isPractice ? undefined : '.*\\S.*'"
                :placeholder="isPractice ? 'Practice Session' : 'e.g. Amsterdam Marathon'"
                :required="!isPractice"
                type="text"
                @input="handleNameInput"
              >
              <span slot="hint">
                {{
                  isPractice
                    ? `Defaults to Practice Session · ${trimmedName.length} / ${MAX_RACE_NAME_LENGTH}`
                    : `${trimmedName.length} / ${MAX_RACE_NAME_LENGTH}`
                }}
              </span>
              <span slot="error">{{ nameError || 'Please enter a race name' }}</span>
            </m3e-form-field>

            <m3e-callout v-if="isPractice" variant="secondary">
              <m3e-icon slot="icon" name="bolt" />
              <span slot="label">Impromptu practice session</span>
              Starts without a schedule and is automatically removed after {{ practiceRetentionHours }} hours of inactivity.
            </m3e-callout>

            <div v-if="!isPractice" class="schedule-section">
              <div class="schedule-fields">
                <m3e-form-field
                  ref="startDateFieldRef"
                  class="full-width"
                  :error="Boolean(startDateError)"
                  variant="outlined"
                >
                  <label slot="label" for="race-start-date-input">Start date (optional)</label>
                  <input
                    id="race-start-date-input"
                    autocomplete="off"
                    class="picker-input"
                    :disabled="submitting"
                    readonly
                    type="text"
                    :value="formattedStartDate"
                    @click="toggleStartDatePicker"
                    @keydown.enter.prevent="toggleStartDatePicker"
                    @keydown.space.prevent="toggleStartDatePicker"
                  >
                  <m3e-icon-button
                    slot="suffix"
                    aria-haspopup="dialog"
                    aria-label="Open calendar"
                    :disabled="submitting"
                    type="button"
                    @click="toggleStartDatePicker"
                  >
                    <m3e-icon name="calendar_today" />
                  </m3e-icon-button>
                  <span v-if="startDateError" slot="error">{{ startDateError }}</span>
                </m3e-form-field>
                <m3e-datepicker
                  id="race-start-datepicker"
                  ref="startDatepickerRef"
                  clearable
                  variant="auto"
                  @change="handleStartDatePickerChange"
                />

                <m3e-form-field
                  ref="startTimeFieldRef"
                  class="full-width"
                  :error="Boolean(startTimeError)"
                  variant="outlined"
                >
                  <label slot="label" for="race-start-time-input">Start time (optional)</label>
                  <input
                    id="race-start-time-input"
                    autocomplete="off"
                    class="picker-input"
                    :disabled="submitting"
                    readonly
                    type="text"
                    :value="formattedStartTime"
                    @click="toggleStartTimePicker"
                    @keydown.enter.prevent="toggleStartTimePicker"
                    @keydown.space.prevent="toggleStartTimePicker"
                  >
                  <m3e-icon-button
                    slot="suffix"
                    aria-haspopup="dialog"
                    aria-label="Open time picker"
                    :disabled="submitting"
                    type="button"
                    @click="toggleStartTimePicker"
                  >
                    <m3e-icon name="schedule" />
                  </m3e-icon-button>
                  <span v-if="startTimeError" slot="error">{{ startTimeError }}</span>
                </m3e-form-field>
                <m3e-timepicker
                  id="race-start-timepicker"
                  ref="startTimepickerRef"
                  format="auto"
                  orientation="auto"
                  variant="auto"
                  @change="handleStartTimePickerChange"
                />
              </div>

              <div class="schedule-footer">
                <span class="schedule-hint">Optional · Uses your local timezone</span>
                <m3e-button
                  v-if="hasScheduleInput"
                  :disabled="submitting"
                  size="small"
                  type="button"
                  variant="text"
                  @click="clearSchedule"
                >
                  <m3e-icon slot="icon" name="close" />
                  Clear schedule
                </m3e-button>
              </div>
            </div>
          </form>
        </m3e-step-panel>

        <m3e-step-panel id="race-step-route">
          <div class="step-panel-stack">
            <input
              ref="fileInputRef"
              accept=".gpx,application/gpx+xml,application/xml,text/xml"
              class="sr-only"
              type="file"
              @change="handleFileInputChange"
            >

            <m3e-card v-if="selectedFile && gpxPreview" class="route-card" variant="filled">
              <div slot="content" class="route-summary">
                <div class="route-summary-main">
                  <m3e-icon class="route-icon" name="route" />
                  <div class="route-summary-text">
                    <div class="route-title">{{ selectedFile.name }}</div>
                    <div class="route-meta">
                      {{ formatGpxPreviewSummary(gpxPreview) }} · {{ formatFileSize(selectedFile.size) }}
                    </div>
                  </div>
                </div>

                <div class="route-actions">
                  <m3e-button :disabled="submitting" variant="tonal" @click="triggerFilePicker">
                    <m3e-icon slot="icon" name="swap_horiz" />
                    Change file
                  </m3e-button>
                  <m3e-button :disabled="submitting" variant="text" @click="clearSelectedFile">
                    Clear
                  </m3e-button>
                </div>
              </div>
            </m3e-card>

            <template v-else-if="mode === 'edit' && existingRoute.length > 0">
              <m3e-card v-if="!removeExistingRoute" class="route-card" variant="filled">
                <div slot="content" class="route-summary">
                  <div class="route-summary-main">
                    <m3e-icon class="route-icon" name="route" />
                    <div class="route-summary-text">
                      <div class="route-title">Current planned route</div>
                      <div class="route-meta">{{ existingRouteSummary }}</div>
                    </div>
                  </div>

                  <div class="route-actions">
                    <m3e-button :disabled="submitting" variant="tonal" @click="triggerFilePicker">
                      <m3e-icon slot="icon" name="upload_file" />
                      Replace GPX
                    </m3e-button>
                    <m3e-button
                      class="remove-route-button"
                      :disabled="submitting"
                      variant="text"
                      @click="markRemoveExistingRoute(true)"
                    >
                      Remove route
                    </m3e-button>
                  </div>
                </div>
              </m3e-card>

              <m3e-card v-else class="route-card" variant="outlined">
                <div slot="content" class="route-summary">
                  <div class="route-summary-main">
                    <m3e-icon class="route-icon route-icon--danger" name="delete_sweep" />
                    <div class="route-summary-text">
                      <div class="route-title">Route will be removed</div>
                      <div class="route-meta">
                        The existing {{ existingRouteSummary }} will be cleared on save.
                      </div>
                    </div>
                  </div>

                  <div class="route-actions">
                    <m3e-button
                      :disabled="submitting"
                      variant="tonal"
                      @click="markRemoveExistingRoute(false)"
                    >
                      Keep current route
                    </m3e-button>
                    <m3e-button :disabled="submitting" variant="text" @click="triggerFilePicker">
                      Upload replacement
                    </m3e-button>
                  </div>
                </div>
              </m3e-card>
            </template>

            <m3e-card
              v-else
              class="dropzone-card"
              :class="{ 'dropzone-card--active': isDraggingFile }"
              variant="outlined"
              @dragenter.prevent="handleDragEnter"
              @dragover.prevent="handleDragOver"
              @dragleave.prevent="handleDragLeave"
              @drop.prevent="handleDrop"
            >
              <div slot="content" class="dropzone-content">
                <m3e-icon class="dropzone-icon" name="upload_file" />
                <div class="dropzone-title">Drop a GPX file here or browse</div>
                <p class="dropzone-subtitle">
                  Optional · .gpx up to {{ formatFileSize(gpxMaxFileSizeBytes) }} for distance &amp; ETA projections
                </p>
                <m3e-button :disabled="submitting" variant="tonal" @click="triggerFilePicker">
                  <m3e-icon slot="icon" name="folder_open" />
                  Choose GPX file
                </m3e-button>
              </div>
            </m3e-card>

            <m3e-callout v-if="gpxError" variant="error">
              <m3e-icon slot="icon" name="error" />
              {{ gpxError }}
            </m3e-callout>
          </div>
        </m3e-step-panel>

        <m3e-step-panel id="race-step-review">
          <div class="step-panel-stack">
            <m3e-card class="review-card" variant="filled">
              <div slot="content" class="review-list">
                <div class="review-row">
                  <span class="review-label">Name</span>
                  <span class="review-value">
                    {{ trimmedName || (isPractice ? 'Practice Session' : '—') }}
                  </span>
                </div>

                <m3e-divider />

                <template v-if="!isPractice">
                  <div class="review-row">
                    <span class="review-label">Scheduled start</span>
                    <span class="review-value">{{ reviewScheduledStart }}</span>
                  </div>

                  <m3e-divider />
                </template>
                <template v-else>
                  <div class="review-row">
                    <span class="review-label">Retention</span>
                    <span class="review-value">
                      Removed after {{ practiceRetentionHours }}h of inactivity
                    </span>
                  </div>

                  <m3e-divider />
                </template>

                <div class="review-row">
                  <span class="review-label">Planned route</span>
                  <span class="review-value">{{ reviewRouteSummary }}</span>
                </div>
              </div>
            </m3e-card>

            <m3e-callout v-if="submitError" variant="error">
              <m3e-icon slot="icon" name="error" />
              {{ submitError }}
            </m3e-callout>

            <m3e-callout v-if="createdRaceWithoutGpx" variant="warning">
              <m3e-icon slot="icon" name="info" />
              {{
                isPractice
                  ? 'The practice session was created, but uploading the GPX route failed. You can retry the upload or keep it without a route.'
                  : 'The race was created, but uploading the GPX route failed. You can retry the upload or keep the race without a route.'
              }}
            </m3e-callout>
          </div>
        </m3e-step-panel>
      </m3e-stepper>
    </div>

    <div slot="actions" class="dialog-actions">
      <m3e-button :disabled="submitting" variant="text" @click="close">
        Cancel
      </m3e-button>

      <div class="dialog-actions-end">
        <m3e-button
          v-if="activeStep > 0 && !createdRaceWithoutGpx"
          :disabled="submitting"
          variant="tonal"
          @click="handleBack"
        >
          Back
        </m3e-button>

        <m3e-button
          v-if="activeStep < 2"
          :disabled="submitting"
          variant="filled"
          @click="handleNext"
        >
          Next
        </m3e-button>

        <template v-else-if="createdRaceWithoutGpx">
          <m3e-button :disabled="submitting" variant="tonal" @click="keepCreatedRaceWithoutGpx">
            Keep without route
          </m3e-button>
          <m3e-button :disabled="submitting" variant="filled" @click="handleSubmit">
            <m3e-icon slot="icon" name="refresh" />
            {{ submitting ? 'Retrying…' : 'Retry upload' }}
          </m3e-button>
        </template>

        <m3e-button
          v-else
          :disabled="!canSubmit"
          variant="filled"
          @click="handleSubmit"
        >
          <m3e-icon slot="icon" :name="mode === 'create' ? 'add' : 'check'" />
          {{ submitButtonLabel }}
        </m3e-button>
      </div>
    </div>
  </m3e-dialog>
</template>

<script setup lang="ts">
import type { M3eDatepickerElement } from '@m3e/web/datepicker'
import type { M3eDialogElement } from '@m3e/web/dialog'
import type { M3eFormFieldElement } from '@m3e/web/form-field'
import type { M3eStepperElement } from '@m3e/web/stepper'
import type { M3eTimepickerElement } from '@m3e/web/timepicker'
import type {
  GpxRoutePreview,
  Race,
  RaceSessionType,
  RaceUpdatePayload,
  RouteCoordinate,
} from '@/types/race'
import { computed, nextTick, ref } from 'vue'
import { raceService } from '@/services/race'
import { useConfigStore } from '@/stores/config'
import { MAX_RACE_NAME_LENGTH } from '@/types/race'
import { formatFileSize, parseGpxRoutePreview, validateGpxFile } from '@/utils/gpx'
import {
  formatScheduledDate,
  formatScheduledStart,
  formatScheduledTime,
  parseScheduledStart,
  toScheduledStartIso,
} from '@/utils/race'
import { formatDistanceKm } from '@/utils/raceMetrics'

type DialogMode = 'create' | 'edit'

const emit = defineEmits<{
  saved: [race: Race, mode: DialogMode]
}>()

const dialogRef = ref<M3eDialogElement | null>(null)
const stepperRef = ref<M3eStepperElement | null>(null)
const detailsFormRef = ref<HTMLFormElement | null>(null)
const nameFieldRef = ref<M3eFormFieldElement | null>(null)
const startDateFieldRef = ref<M3eFormFieldElement | null>(null)
const startTimeFieldRef = ref<M3eFormFieldElement | null>(null)
const startDatepickerRef = ref<M3eDatepickerElement | null>(null)
const startTimepickerRef = ref<M3eTimepickerElement | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)

const configStore = useConfigStore()
const mode = ref<DialogMode>('create')
const sessionType = ref<RaceSessionType>('race')
const activeStep = ref(0)
const editingRace = ref<Race | null>(null)
const createdRaceWithoutGpx = ref<Race | null>(null)

const isPractice = computed(() => sessionType.value === 'practice')
const practiceRetentionHours = computed(() => configStore.practiceRetentionHours)
const gpxMaxFileSizeBytes = computed(() => configStore.gpxMaxFileSizeBytes)
const gpxMaxPoints = computed(() => configStore.gpxMaxPoints)
const dialogHeaderIcon = computed(() => {
  if (mode.value === 'edit') return 'edit'
  return isPractice.value ? 'bolt' : 'add_circle'
})
const dialogHeaderTitle = computed(() => {
  if (mode.value === 'edit') {
    return isPractice.value ? 'Edit Practice Session' : 'Edit Race'
  }
  return isPractice.value ? 'Start Practice Session' : 'Create Race'
})

const name = ref('')
const nameError = ref('')
const startDate = ref<Date | null>(null)
const startTime = ref<Date | null>(null)
const startDateError = ref('')
const startTimeError = ref('')
const existingRoute = ref<RouteCoordinate[]>([])
const removeExistingRoute = ref(false)

const selectedFile = ref<File | null>(null)
const gpxPreview = ref<GpxRoutePreview | null>(null)
const gpxError = ref('')
const isDraggingFile = ref(false)

const submitting = ref(false)
const submitError = ref('')

const trimmedName = computed(() => name.value.trim())

const formattedStartDate = computed(() => formatScheduledDate(startDate.value))
const formattedStartTime = computed(() => formatScheduledTime(startTime.value))
const hasScheduleInput = computed(() => startDate.value !== null || startTime.value !== null)
const scheduledStartIso = computed(() => toScheduledStartIso(startDate.value, startTime.value))
const reviewScheduledStart = computed(
  () => formatScheduledStart(scheduledStartIso.value) || 'Not scheduled',
)
const detailsStepError = computed(
  () => nameError.value || startDateError.value || startTimeError.value,
)
const isScheduleComplete = computed(
  () => !hasScheduleInput.value || (startDate.value !== null && startTime.value !== null),
)

const existingRouteDistanceKm = computed(() =>
  raceService.calculateRouteDistanceKm(existingRoute.value),
)

const existingRouteSummary = computed(() => {
  const pts = `${existingRoute.value.length.toLocaleString()} points`
  return existingRouteDistanceKm.value !== null
    ? `${formatDistanceKm(existingRouteDistanceKm.value)} · ${pts}`
    : pts
})

const reviewRouteSummary = computed(() => {
  if (selectedFile.value && gpxPreview.value) {
    return `Upload "${selectedFile.value.name}" (${formatGpxPreviewSummary(gpxPreview.value)})`
  }
  if (mode.value === 'edit' && existingRoute.value.length > 0) {
    return removeExistingRoute.value
      ? 'Remove current route'
      : `Keep current route (${existingRouteSummary.value})`
  }
  return 'No GPX route'
})

const canSubmit = computed(() => {
  if (
    submitting.value ||
    gpxError.value ||
    (!isPractice.value && (startDateError.value || startTimeError.value || !isScheduleComplete.value))
  ) {
    return false
  }
  if (isPractice.value) {
    return trimmedName.value.length <= MAX_RACE_NAME_LENGTH
  }
  return trimmedName.value.length > 0 && trimmedName.value.length <= MAX_RACE_NAME_LENGTH
})

const submitButtonLabel = computed(() => {
  if (submitting.value) {
    return mode.value === 'create' ? (isPractice.value ? 'Starting…' : 'Creating…') : 'Saving…'
  }
  if (mode.value === 'create') {
    return isPractice.value ? 'Start practice' : 'Create race'
  }
  return 'Save changes'
})

function formatGpxPreviewSummary(preview: GpxRoutePreview): string {
  const pts = `${preview.pointCount.toLocaleString()} ${preview.pointCount === 1 ? 'point' : 'points'}`
  return preview.distanceKm !== null ? `${formatDistanceKm(preview.distanceKm)} · ${pts}` : pts
}

function resetStepperToFirstStep(): void {
  const stepper = stepperRef.value
  if (!stepper) return
  for (const step of stepper.steps) {
    step.completed = false
    step.invalid = false
  }
  stepper.moveTo(0)
  activeStep.value = 0
}

async function syncScheduleFields(): Promise<void> {
  await nextTick()
  startDateFieldRef.value?.notifyControlStateChange(false)
  startTimeFieldRef.value?.notifyControlStateChange(false)
}

function resetFormState(): void {
  editingRace.value = null
  createdRaceWithoutGpx.value = null
  name.value = ''
  nameError.value = ''
  startDate.value = null
  startTime.value = null
  startDateError.value = ''
  startTimeError.value = ''
  existingRoute.value = []
  removeExistingRoute.value = false
  selectedFile.value = null
  gpxPreview.value = null
  gpxError.value = ''
  isDraggingFile.value = false
  submitting.value = false
  submitError.value = ''
  if (fileInputRef.value) {
    fileInputRef.value.value = ''
  }
}

async function openCreate(): Promise<void> {
  mode.value = 'create'
  sessionType.value = 'race'
  resetFormState()
  await dialogRef.value?.show()
  await nextTick()
  resetStepperToFirstStep()
  await syncScheduleFields()
  nameFieldRef.value?.notifyControlStateChange(false)
}

async function openCreatePractice(): Promise<void> {
  mode.value = 'create'
  sessionType.value = 'practice'
  resetFormState()
  await dialogRef.value?.show()
  await nextTick()
  resetStepperToFirstStep()
  nameFieldRef.value?.notifyControlStateChange(false)
}

async function openEdit(race: Race): Promise<void> {
  mode.value = 'edit'
  sessionType.value = race.session_type ?? 'race'
  resetFormState()
  editingRace.value = race
  name.value = race.name
  const parsed = isPractice.value ? null : parseScheduledStart(race.scheduled_start_at)
  startDate.value = parsed
  startTime.value = parsed
  existingRoute.value = race.route ?? []
  await dialogRef.value?.show()
  await nextTick()
  resetStepperToFirstStep()
  await syncScheduleFields()
  nameFieldRef.value?.notifyControlStateChange(false)
}

function close(): void {
  if (submitting.value) return
  if (createdRaceWithoutGpx.value) {
    emit('saved', createdRaceWithoutGpx.value, 'create')
    createdRaceWithoutGpx.value = null
  }
  void dialogRef.value?.hide('cancel')
}

function handleDialogClosed(): void {
  if (createdRaceWithoutGpx.value) {
    emit('saved', createdRaceWithoutGpx.value, 'create')
  }
  startDatepickerRef.value?.hide()
  startTimepickerRef.value?.hide()
  resetFormState()
  resetStepperToFirstStep()
  void syncScheduleFields()
}

function validateDetailsStep(): boolean {
  const trimmed = trimmedName.value
  let error = ''
  if (!isPractice.value && trimmed.length === 0) {
    error = 'Please enter a race name'
  } else if (trimmed.length > MAX_RACE_NAME_LENGTH) {
    error = `Name cannot exceed ${MAX_RACE_NAME_LENGTH} characters`
  }

  let dateErr = ''
  let timeErr = ''
  if (!isPractice.value) {
    if (startDate.value !== null && startTime.value === null) {
      timeErr = 'Please enter a start time'
    } else if (startTime.value !== null && startDate.value === null) {
      dateErr = 'Please enter a start date'
    }
  }

  nameError.value = error
  startDateError.value = dateErr
  startTimeError.value = timeErr
  const detailsStep = stepperRef.value?.steps[0]
  if (detailsStep) {
    detailsStep.invalid = Boolean(error || dateErr || timeErr)
  }
  return !error && !dateErr && !timeErr
}

function handleNameInput(): void {
  if (nameError.value) {
    validateDetailsStep()
  }
}

function toggleStartDatePicker(event: Event): void {
  const picker = startDatepickerRef.value
  const trigger = event.currentTarget as HTMLElement | null
  if (!picker || !trigger) return
  if (!picker.isOpen) {
    const now = new Date()
    const initial = startDate.value ?? new Date(now.getFullYear(), now.getMonth(), now.getDate())
    picker.startAt = initial
    picker.date = initial
  }
  void picker.toggle(trigger, startDateFieldRef.value ?? undefined)
}

function toggleStartTimePicker(event: Event): void {
  const picker = startTimepickerRef.value
  const trigger = event.currentTarget as HTMLElement | null
  if (!picker || !trigger) return
  if (!picker.isOpen) {
    const now = new Date()
    const initial =
      startTime.value ??
      new Date(now.getFullYear(), now.getMonth(), now.getDate(), now.getHours(), now.getMinutes(), 0, 0)
    picker.date = initial
  }
  void picker.toggle(trigger, startTimeFieldRef.value ?? undefined)
}

async function handleStartDatePickerChange(): Promise<void> {
  startDate.value = startDatepickerRef.value?.date ?? null
  await syncScheduleFields()
  if (startDateError.value || startTimeError.value) {
    validateDetailsStep()
  }
}

async function handleStartTimePickerChange(): Promise<void> {
  startTime.value = startTimepickerRef.value?.date ?? null
  await syncScheduleFields()
  if (startDateError.value || startTimeError.value) {
    validateDetailsStep()
  }
}

function clearSchedule(): void {
  startDate.value = null
  startTime.value = null
  startDateError.value = ''
  startTimeError.value = ''
  const detailsStep = stepperRef.value?.steps[0]
  if (detailsStep) {
    detailsStep.invalid = Boolean(nameError.value)
  }
  void syncScheduleFields()
}

function handleStepperChange(): void {
  const nextIndex = stepperRef.value?.selectedIndex ?? 0
  if (activeStep.value === 0 && nextIndex !== 0) {
    validateDetailsStep()
  }
  activeStep.value = nextIndex >= 0 ? nextIndex : 0
}

function handleBack(): void {
  stepperRef.value?.movePrevious()
  activeStep.value = stepperRef.value?.selectedIndex ?? 0
}

function handleNext(): void {
  if (activeStep.value === 0) {
    const valid = validateDetailsStep()
    if (!valid) {
      detailsFormRef.value?.reportValidity()
      return
    }
  }
  if (activeStep.value === 1 && gpxError.value) {
    return
  }
  stepperRef.value?.moveNext()
  activeStep.value = stepperRef.value?.selectedIndex ?? activeStep.value
}

function triggerFilePicker(): void {
  fileInputRef.value?.click()
}

function clearSelectedFile(): void {
  selectedFile.value = null
  gpxPreview.value = null
  gpxError.value = ''
  if (fileInputRef.value) {
    fileInputRef.value.value = ''
  }
}

function markRemoveExistingRoute(remove: boolean): void {
  removeExistingRoute.value = remove
  gpxError.value = ''
}

async function processSelectedFile(file: File): Promise<void> {
  gpxError.value = ''
  submitError.value = ''

  const fileError = validateGpxFile(file, gpxMaxFileSizeBytes.value)
  if (fileError) {
    gpxError.value = fileError
    selectedFile.value = null
    gpxPreview.value = null
    return
  }

  try {
    const xmlText = await file.text()
    const preview = parseGpxRoutePreview(xmlText, gpxMaxPoints.value)
    selectedFile.value = file
    gpxPreview.value = preview
    removeExistingRoute.value = false
  } catch (err) {
    selectedFile.value = null
    gpxPreview.value = null
    gpxError.value = err instanceof Error ? err.message : 'Unable to parse GPX file'
  }
}

function handleFileInputChange(event: Event): void {
  const input = event.target as HTMLInputElement | null
  const file = input?.files?.[0]
  if (file) {
    void processSelectedFile(file)
  }
}

function handleDragEnter(): void {
  if (!submitting.value) {
    isDraggingFile.value = true
  }
}

function handleDragOver(): void {
  if (!submitting.value) {
    isDraggingFile.value = true
  }
}

function handleDragLeave(event: DragEvent): void {
  const currentTarget = event.currentTarget as HTMLElement | null
  const related = event.relatedTarget as Node | null
  if (!currentTarget || !related || !currentTarget.contains(related)) {
    isDraggingFile.value = false
  }
}

function handleDrop(event: DragEvent): void {
  isDraggingFile.value = false
  if (submitting.value) return
  const file = event.dataTransfer?.files?.[0]
  if (file) {
    void processSelectedFile(file)
  }
}

async function keepCreatedRaceWithoutGpx(): Promise<void> {
  if (!createdRaceWithoutGpx.value || submitting.value) return
  const savedRace = createdRaceWithoutGpx.value
  createdRaceWithoutGpx.value = null
  emit('saved', savedRace, 'create')
  await dialogRef.value?.hide('saved')
}

async function handleSubmit(): Promise<void> {
  if (!validateDetailsStep()) {
    stepperRef.value?.moveTo(0)
    activeStep.value = 0
    return
  }
  if (submitting.value || gpxError.value) return

  submitting.value = true
  submitError.value = ''

  try {
    if (mode.value === 'create') {
      let currentRace = createdRaceWithoutGpx.value
      if (!currentRace) {
        currentRace = await raceService.createRace(
          isPractice.value
            ? {
                session_type: 'practice',
                name: trimmedName.value || undefined,
              }
            : {
                session_type: 'race',
                name: trimmedName.value,
                scheduled_start_at: scheduledStartIso.value,
              },
        )
      }

      if (selectedFile.value) {
        try {
          currentRace = await raceService.uploadRaceGpx(currentRace.uid, selectedFile.value)
        } catch (err) {
          createdRaceWithoutGpx.value = currentRace
          submitError.value =
            err instanceof Error ? err.message : 'Failed to upload GPX route'
          return
        }
      }

      createdRaceWithoutGpx.value = null
      emit('saved', currentRace, 'create')
      await dialogRef.value?.hide('saved')
      return
    }

    const original = editingRace.value
    if (!original) return

    let currentRace = original
    const updatePayload: RaceUpdatePayload = {}
    const nextName = isPractice.value ? trimmedName.value || 'Practice Session' : trimmedName.value
    if (nextName !== original.name) {
      updatePayload.name = nextName
    }
    if (!isPractice.value) {
      const originalScheduledIso =
        parseScheduledStart(original.scheduled_start_at)?.toISOString() ?? null
      if (scheduledStartIso.value !== originalScheduledIso) {
        updatePayload.scheduled_start_at = scheduledStartIso.value
      }
    }

    if (updatePayload.name !== undefined || updatePayload.scheduled_start_at !== undefined) {
      currentRace = await raceService.updateRace(original.uid, updatePayload)
    }

    if (selectedFile.value) {
      currentRace = await raceService.uploadRaceGpx(original.uid, selectedFile.value)
    } else if (removeExistingRoute.value && existingRoute.value.length > 0) {
      currentRace = await raceService.deleteRaceGpx(original.uid)
    }

    emit('saved', currentRace, 'edit')
    await dialogRef.value?.hide('saved')
  } catch (err) {
    submitError.value = err instanceof Error ? err.message : 'Unable to save race'
  } finally {
    submitting.value = false
  }
}

defineExpose({ openCreate, openCreatePractice, openEdit, close })
</script>

<style scoped>
.race-form-dialog {
  --m3e-dialog-min-width: min(38rem, 94vw);
  --m3e-dialog-max-width: min(38rem, 94vw);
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
}

.race-stepper {
  --m3e-step-panel-padding: 1rem 0.25rem 0.25rem;
}

.step-badge-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 1em;
  --m3e-icon-size: 1rem;
}

.step-form,
.step-panel-stack {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.full-width {
  width: 100%;
}

.schedule-section {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.schedule-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.75rem;
}

.picker-input {
  cursor: pointer;
}

.schedule-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  min-height: 2rem;
}

.schedule-hint {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-small-font-size);
}

@media (max-width: 520px) {
  .schedule-fields {
    grid-template-columns: minmax(0, 1fr);
  }
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

.dropzone-card {
  transition:
    border-color var(--md-sys-motion-duration-short4) var(--md-sys-motion-easing-standard),
    background-color var(--md-sys-motion-duration-short4) var(--md-sys-motion-easing-standard);
}

.dropzone-card--active {
  --m3e-outlined-card-outline-color: var(--md-sys-color-primary);
  --m3e-outlined-card-container-color: var(--md-sys-color-primary-container);
}

.dropzone-content {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 0.5rem;
  padding-block: 1.25rem;
}

.dropzone-icon {
  font-size: 2.25rem;
  color: var(--md-sys-color-primary);
}

.dropzone-title {
  font-size: var(--md-sys-typescale-title-medium-font-size);
  font-weight: 500;
}

.dropzone-subtitle {
  margin: 0 0 0.25rem;
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-small-font-size);
}

.route-card {
  --m3e-filled-card-container-color: var(--md-sys-color-surface-container-high);
}

.route-summary {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.route-summary-main {
  display: flex;
  align-items: flex-start;
  gap: 0.75rem;
}

.route-icon {
  color: var(--md-sys-color-primary);
  margin-top: 0.125rem;
}

.route-icon--danger {
  color: var(--md-sys-color-error);
}

.route-summary-text {
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
  min-width: 0;
}

.route-title {
  font-weight: 500;
  word-break: break-word;
}

.route-meta {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-small-font-size);
}

.route-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.remove-route-button {
  --m3e-text-button-label-text-color: var(--md-sys-color-error);
}

.review-card {
  --m3e-filled-card-container-color: var(--md-sys-color-surface-container-high);
}

.review-list {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.review-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 1rem;
}

.review-label {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-medium-font-size);
  flex: none;
}

.review-value {
  font-weight: 500;
  text-align: end;
  word-break: break-word;
}

.dialog-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  width: 100%;
}

.dialog-actions-end {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}
</style>
