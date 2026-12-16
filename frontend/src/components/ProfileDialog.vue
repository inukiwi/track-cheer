<template>
  <m3e-dialog
    ref="dialogRef"
    class="profile-dialog"
    :disable-close="submitting"
    dismissible
    @closed="handleDialogClosed"
  >
    <span slot="header" class="dialog-title">
      <m3e-icon class="dialog-title-icon" name="account_circle" optical-size="36" />
      <span>Account Settings</span>
    </span>

    <div class="dialog-body">
      <m3e-segmented-button
        class="mode-selector"
        :disabled="submitting"
        @change="handleModeChange"
      >
        <m3e-button-segment :checked="mode === 'profile'" value="profile">
          <m3e-icon slot="icon" name="person" />
          Profile
        </m3e-button-segment>
        <m3e-button-segment :checked="mode === 'password'" value="password">
          <m3e-icon slot="icon" name="lock" />
          Password
        </m3e-button-segment>
      </m3e-segmented-button>

      <template v-if="mode === 'profile'">
        <m3e-card class="account-summary-card" variant="filled">
          <div slot="content" class="account-summary-row">
            <span class="account-summary-label">Username</span>
            <span class="account-summary-value">{{ authStore.user?.username || '—' }}</span>
          </div>
        </m3e-card>

        <form
          key="profile-form"
          ref="profileFormRef"
          class="profile-form"
          novalidate
          @submit.prevent="handleProfileSubmit"
        >
          <m3e-form-field
            ref="displayNameFieldRef"
            class="full-width"
            hide-subscript="never"
            variant="outlined"
          >
            <label slot="label" for="profile-display-name">Display name</label>
            <input
              id="profile-display-name"
              v-model="displayName"
              autocomplete="name"
              :disabled="submitting"
              :maxlength="MAX_DISPLAY_NAME_LENGTH"
              :placeholder="authStore.user?.username || ''"
              type="text"
              @keydown.enter.prevent="handleProfileSubmit"
            >
            <m3e-icon-button
              id="profile-display-name-info"
              slot="suffix"
              aria-label="About display name"
              type="button"
              @click="toggleDisplayNameTooltip"
            >
              <m3e-icon name="info" />
            </m3e-icon-button>
            <span slot="hint">
              Leave blank to use your username ({{ authStore.user?.username }})
            </span>
          </m3e-form-field>

          <m3e-form-field ref="emailFieldRef" class="full-width" variant="outlined">
            <label slot="label" for="profile-email">Email</label>
            <input
              id="profile-email"
              v-model.trim="email"
              autocomplete="email"
              :disabled="submitting || pendingEmailAction"
              maxlength="254"
              required
              type="email"
              @keydown.enter.prevent="handleProfileSubmit"
            >
            <span slot="error">{{ emailError }}</span>
          </m3e-form-field>

          <m3e-callout v-if="authStore.user?.pending_email" variant="secondary">
            <m3e-icon slot="icon" name="mark_email_unread" />
            <span slot="label">Pending email verification</span>
            <span>
              We sent a verification link to <strong>{{ authStore.user.pending_email }}</strong>.
              Your current email remains active until verified.
            </span>
            <div class="pending-email-actions">
              <m3e-button
                :disabled="submitting || pendingEmailAction"
                type="button"
                variant="tonal"
                @click="handleResendEmailChange"
              >
                Resend
              </m3e-button>
              <m3e-button
                :disabled="submitting || pendingEmailAction"
                type="button"
                variant="text"
                @click="handleCancelPendingEmail"
              >
                Cancel
              </m3e-button>
            </div>
          </m3e-callout>

          <template v-if="emailChanged">
            <m3e-divider class="field-group-divider" />

            <m3e-form-field
              ref="emailPasswordFieldRef"
              class="full-width"
              hide-subscript="never"
              variant="outlined"
            >
              <label slot="label" for="profile-email-current-password">Current password</label>
              <input
                id="profile-email-current-password"
                v-model="emailCurrentPassword"
                autocomplete="current-password"
                :disabled="submitting || pendingEmailAction"
                maxlength="128"
                required
                :type="showEmailCurrentPassword ? 'text' : 'password'"
                @keydown.enter.prevent="handleProfileSubmit"
              >
              <m3e-icon-button
                slot="suffix"
                :aria-label="showEmailCurrentPassword ? 'Hide password' : 'Show password'"
                :disabled="submitting || pendingEmailAction"
                type="button"
                @click="showEmailCurrentPassword = !showEmailCurrentPassword"
              >
                <m3e-icon :name="showEmailCurrentPassword ? 'visibility_off' : 'visibility'" />
              </m3e-icon-button>
              <span slot="hint">{{ emailPasswordHint }}</span>
              <span slot="error">Please enter your current password</span>
            </m3e-form-field>
          </template>
        </form>

        <m3e-tooltip
          ref="displayNameTooltipRef"
          class="info-tooltip"
          for="profile-display-name-info"
          position="above"
        >
          Used on your profile, races, and when you send cheer messages.
        </m3e-tooltip>
      </template>

      <form
        v-else
        key="password-form"
        ref="passwordFormRef"
        class="profile-form"
        novalidate
        @submit.prevent="handlePasswordSubmit"
      >
        <m3e-form-field ref="currentPasswordFieldRef" class="full-width" variant="outlined">
          <label slot="label" for="profile-current-password">Current password</label>
          <input
            id="profile-current-password"
            v-model="currentPassword"
            autocomplete="current-password"
            :disabled="submitting"
            maxlength="128"
            required
            :type="showCurrentPassword ? 'text' : 'password'"
            @input="clearPasswordErrors"
            @keydown.enter.prevent="handlePasswordSubmit"
          >
          <m3e-icon-button
            slot="suffix"
            :aria-label="showCurrentPassword ? 'Hide password' : 'Show password'"
            :disabled="submitting"
            type="button"
            @click="showCurrentPassword = !showCurrentPassword"
          >
            <m3e-icon :name="showCurrentPassword ? 'visibility_off' : 'visibility'" />
          </m3e-icon-button>
          <span slot="error">Please enter your current password</span>
        </m3e-form-field>

        <m3e-divider class="field-group-divider" />

        <m3e-form-field
          ref="newPasswordFieldRef"
          class="full-width"
          hide-subscript="never"
          variant="outlined"
        >
          <label slot="label" for="profile-new-password">New password</label>
          <input
            id="profile-new-password"
            v-model="newPassword"
            autocomplete="new-password"
            :disabled="submitting"
            maxlength="128"
            minlength="8"
            required
            :type="showNewPassword ? 'text' : 'password'"
            @input="clearPasswordErrors"
            @keydown.enter.prevent="handlePasswordSubmit"
          >
          <m3e-icon-button
            slot="suffix"
            :aria-label="showNewPassword ? 'Hide password' : 'Show password'"
            :disabled="submitting"
            type="button"
            @click="showNewPassword = !showNewPassword"
          >
            <m3e-icon :name="showNewPassword ? 'visibility_off' : 'visibility'" />
          </m3e-icon-button>
          <span slot="hint">At least 8 characters</span>
          <span slot="error">{{ newPasswordError }}</span>
        </m3e-form-field>

        <m3e-form-field ref="confirmPasswordFieldRef" class="full-width" variant="outlined">
          <label slot="label" for="profile-confirm-password">Confirm new password</label>
          <input
            id="profile-confirm-password"
            v-model="confirmNewPassword"
            autocomplete="new-password"
            :disabled="submitting"
            maxlength="128"
            required
            :type="showConfirmNewPassword ? 'text' : 'password'"
            @input="clearPasswordErrors"
            @keydown.enter.prevent="handlePasswordSubmit"
          >
          <m3e-icon-button
            slot="suffix"
            :aria-label="showConfirmNewPassword ? 'Hide password' : 'Show password'"
            :disabled="submitting"
            type="button"
            @click="showConfirmNewPassword = !showConfirmNewPassword"
          >
            <m3e-icon :name="showConfirmNewPassword ? 'visibility_off' : 'visibility'" />
          </m3e-icon-button>
          <span slot="error">{{ confirmPasswordError || 'Please confirm your new password' }}</span>
        </m3e-form-field>
      </form>

      <m3e-callout v-if="errorMessage" variant="error">
        <m3e-icon slot="icon" name="error" />
        {{ errorMessage }}
      </m3e-callout>
    </div>

    <div slot="actions" class="dialog-actions">
      <m3e-button :disabled="submitting" variant="text" @click="close">
        Cancel
      </m3e-button>
      <m3e-button :disabled="!canSubmit" variant="filled" @click="handleSubmit">
        <m3e-icon slot="icon" :name="mode === 'profile' ? 'check' : 'lock_reset'" />
        {{ submitButtonLabel }}
      </m3e-button>
    </div>
  </m3e-dialog>
</template>

<script setup lang="ts">
import type { M3eDialogElement } from '@m3e/web/dialog'
import type { M3eFormFieldElement } from '@m3e/web/form-field'
import type { M3eSegmentedButtonElement } from '@m3e/web/segmented-button'
import type { M3eTooltipElement } from '@m3e/web/tooltip'
import type { UpdateProfilePayload } from '@/types/auth'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, nextTick, ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useConfigStore } from '@/stores/config'
import { MAX_DISPLAY_NAME_LENGTH } from '@/types/auth'

type DialogMode = 'profile' | 'password'

const authStore = useAuthStore()
const configStore = useConfigStore()

const dialogRef = ref<M3eDialogElement | null>(null)
const profileFormRef = ref<HTMLFormElement | null>(null)
const passwordFormRef = ref<HTMLFormElement | null>(null)
const displayNameFieldRef = ref<M3eFormFieldElement | null>(null)
const emailFieldRef = ref<M3eFormFieldElement | null>(null)
const emailPasswordFieldRef = ref<M3eFormFieldElement | null>(null)
const currentPasswordFieldRef = ref<M3eFormFieldElement | null>(null)
const newPasswordFieldRef = ref<M3eFormFieldElement | null>(null)
const confirmPasswordFieldRef = ref<M3eFormFieldElement | null>(null)
const displayNameTooltipRef = ref<M3eTooltipElement | null>(null)

const mode = ref<DialogMode>('profile')
const displayName = ref('')
const email = ref('')
const emailCurrentPassword = ref('')
const showEmailCurrentPassword = ref(false)

const currentPassword = ref('')
const newPassword = ref('')
const confirmNewPassword = ref('')
const showCurrentPassword = ref(false)
const showNewPassword = ref(false)
const showConfirmNewPassword = ref(false)
const confirmPasswordError = ref('')

const submitting = ref(false)
const pendingEmailAction = ref(false)
const errorMessage = ref('')

const normalizedDisplayName = computed(() => displayName.value.trim() || null)
const normalizedEmail = computed(() => email.value.trim().toLowerCase())

const emailPasswordHint = computed(() =>
  configStore.emailEnabled
    ? 'Required to request an email change (a verification link will be sent to the new address)'
    : 'Required to confirm your new email address',
)

const emailError = computed(() =>
  normalizedEmail.value ? 'Please enter a valid email address' : 'Please enter your email address',
)

const newPasswordError = computed(() =>
  newPassword.value ? 'Password must be at least 8 characters' : 'Please enter a new password',
)

const displayNameChanged = computed(
  () => normalizedDisplayName.value !== (authStore.user?.display_name ?? null),
)

const emailChanged = computed(
  () => Boolean(authStore.user?.email) && normalizedEmail.value !== authStore.user?.email,
)

const canSubmit = computed(() => {
  if (submitting.value) return false
  if (mode.value === 'profile') {
    const hasChanges = displayNameChanged.value || emailChanged.value
    if (!hasChanges) return false
    if ((normalizedDisplayName.value?.length ?? 0) > MAX_DISPLAY_NAME_LENGTH) return false
    if (emailChanged.value && (!normalizedEmail.value || !emailCurrentPassword.value)) {
      return false
    }
    return true
  }
  return Boolean(currentPassword.value && newPassword.value && confirmNewPassword.value)
})

const submitButtonLabel = computed(() => {
  if (mode.value === 'profile') {
    return submitting.value ? 'Saving…' : 'Save'
  }
  return submitting.value ? 'Updating…' : 'Update password'
})

watch(emailChanged, async (changed) => {
  if (!changed) {
    emailCurrentPassword.value = ''
    showEmailCurrentPassword.value = false
    return
  }
  await nextTick()
  emailPasswordFieldRef.value?.notifyControlStateChange(false)
})

watch(confirmPasswordError, (message) => {
  if (confirmPasswordFieldRef.value) {
    confirmPasswordFieldRef.value.error = Boolean(message)
  }
})

function resetFields(initialDisplayName = '', initialEmail = ''): void {
  mode.value = 'profile'
  displayName.value = initialDisplayName
  email.value = initialEmail
  emailCurrentPassword.value = ''
  showEmailCurrentPassword.value = false
  currentPassword.value = ''
  newPassword.value = ''
  confirmNewPassword.value = ''
  showCurrentPassword.value = false
  showNewPassword.value = false
  showConfirmNewPassword.value = false
  confirmPasswordError.value = ''
  errorMessage.value = ''
  submitting.value = false
  pendingEmailAction.value = false
}

async function syncProfileFieldStates(): Promise<void> {
  await nextTick()
  displayNameFieldRef.value?.notifyControlStateChange(false)
  emailFieldRef.value?.notifyControlStateChange(false)
  emailPasswordFieldRef.value?.notifyControlStateChange(false)
}

async function open(): Promise<void> {
  void configStore.loadConfig().catch(() => {})
  resetFields(authStore.user?.display_name ?? '', authStore.user?.email ?? '')
  await dialogRef.value?.show()
  await syncProfileFieldStates()
}

function close(): void {
  if (submitting.value) return
  void dialogRef.value?.hide('cancel')
}

function handleDialogClosed(): void {
  resetFields()
}

function handleModeChange(event: Event): void {
  const target = event.currentTarget as M3eSegmentedButtonElement | null
  const nextMode = target?.value
  if (nextMode !== 'profile' && nextMode !== 'password') return
  if (nextMode === mode.value) return

  mode.value = nextMode
  errorMessage.value = ''
  confirmPasswordError.value = ''
  if (nextMode === 'profile') {
    void syncProfileFieldStates()
  }
}

function toggleDisplayNameTooltip(): void {
  const tooltip = displayNameTooltipRef.value
  if (!tooltip) return
  if (tooltip.isOpen) {
    tooltip.hide()
  } else {
    tooltip.show()
  }
}

function clearPasswordErrors(): void {
  if (confirmPasswordError.value) {
    confirmPasswordError.value = ''
  }
  if (errorMessage.value) {
    errorMessage.value = ''
  }
}

function handleSubmit(): void {
  if (mode.value === 'profile') {
    void handleProfileSubmit()
  } else {
    void handlePasswordSubmit()
  }
}

async function handleProfileSubmit(): Promise<void> {
  if (submitting.value) return
  emailFieldRef.value?.notifyControlStateChange(true)
  if (emailChanged.value) {
    emailPasswordFieldRef.value?.notifyControlStateChange(true)
  }
  if (profileFormRef.value && !profileFormRef.value.checkValidity()) return
  if (!canSubmit.value) return

  const payload: UpdateProfilePayload = {}
  if (displayNameChanged.value) {
    payload.display_name = normalizedDisplayName.value
  }
  if (emailChanged.value) {
    payload.email = normalizedEmail.value
    payload.current_password = emailCurrentPassword.value
  }

  submitting.value = true
  errorMessage.value = ''

  try {
    const updated = await authStore.updateProfile(payload)
    await dialogRef.value?.hide('saved')
    if (emailChanged.value && updated.pending_email) {
      M3eSnackbar.open(`Verification link sent to ${updated.pending_email}`, { duration: 4500 })
    } else {
      M3eSnackbar.open('Profile updated', { duration: 3500 })
    }
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to update profile'
  } finally {
    submitting.value = false
  }
}

async function handleResendEmailChange(): Promise<void> {
  if (pendingEmailAction.value || submitting.value) return
  pendingEmailAction.value = true
  errorMessage.value = ''
  try {
    const res = await authStore.resendEmailChange()
    M3eSnackbar.open(res.detail, { duration: 3500 })
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to resend verification email'
  } finally {
    pendingEmailAction.value = false
  }
}

async function handleCancelPendingEmail(): Promise<void> {
  if (pendingEmailAction.value || submitting.value) return
  pendingEmailAction.value = true
  errorMessage.value = ''
  try {
    await authStore.cancelPendingEmail()
    M3eSnackbar.open('Pending email change canceled', { duration: 3500 })
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to cancel pending email change'
  } finally {
    pendingEmailAction.value = false
  }
}

async function handlePasswordSubmit(): Promise<void> {
  if (submitting.value) return
  currentPasswordFieldRef.value?.notifyControlStateChange(true)
  newPasswordFieldRef.value?.notifyControlStateChange(true)
  confirmPasswordFieldRef.value?.notifyControlStateChange(true)
  if (passwordFormRef.value && !passwordFormRef.value.checkValidity()) return

  if (newPassword.value !== confirmNewPassword.value) {
    confirmPasswordError.value = 'Passwords do not match'
    return
  }
  if (newPassword.value === currentPassword.value) {
    errorMessage.value = 'New password must be different from your current password'
    return
  }
  if (!canSubmit.value) return

  submitting.value = true
  errorMessage.value = ''
  confirmPasswordError.value = ''

  try {
    await authStore.changePassword({
      current_password: currentPassword.value,
      new_password: newPassword.value,
    })
    await dialogRef.value?.hide('saved')
    M3eSnackbar.open('Password updated', { duration: 3500 })
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to update password'
  } finally {
    submitting.value = false
  }
}

defineExpose({ open, close })
</script>

<style scoped>
.profile-dialog {
  --m3e-dialog-min-width: min(28rem, 92vw);
  --m3e-dialog-max-width: min(28rem, 92vw);
  --m3e-dialog-max-height: calc(100dvh - 3rem);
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
  gap: 1rem;
}

.mode-selector {
  width: 100%;
}

.account-summary-card {
  --m3e-filled-card-container-color: var(--md-sys-color-surface-container-high);
}

.account-summary-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 1rem;
}

.account-summary-label {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-medium-font-size);
  flex: none;
}

.account-summary-value {
  font-weight: 500;
  text-align: end;
  word-break: break-word;
}

.profile-form {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.field-group-divider {
  margin-block: 0.25rem;
}

.full-width {
  width: 100%;
}

.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
}

.pending-email-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-top: 0.5rem;
}

.info-tooltip {
  --m3e-tooltip-max-width: 16rem;
}
</style>
