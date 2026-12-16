<template>
  <div class="tab-panel-stack">
    <m3e-card variant="outlined">
      <div slot="content" class="card-section">
        <div class="section-heading">
          <m3e-heading level="2" size="medium" variant="title">Users</m3e-heading>
          <p class="section-subtitle">
            Search users, grant or revoke admin access, activate or deactivate accounts, and verify emails.
          </p>
        </div>

        <form class="search-row" @submit.prevent="loadUsers">
          <m3e-form-field class="search-input" variant="outlined">
            <m3e-icon slot="prefix" name="search" />
            <label slot="label" for="admin-user-search">Search users</label>
            <input
              id="admin-user-search"
              v-model="searchQuery"
              placeholder="Username, display name, or email"
              type="search"
            >
            <m3e-icon-button
              v-if="searchQuery"
              slot="suffix"
              aria-label="Clear search"
              type="button"
              @click="clearSearch"
            >
              <m3e-icon name="close" />
            </m3e-icon-button>
          </m3e-form-field>
          <m3e-button :disabled="loading" type="submit" variant="tonal">Search</m3e-button>
        </form>

        <m3e-callout v-if="errorMessage" variant="error">
          <m3e-icon slot="icon" name="error" />
          {{ errorMessage }}
        </m3e-callout>

        <div v-if="loading" class="state-center">
          <m3e-loading-indicator />
        </div>

        <p v-else-if="users.length === 0" class="empty-state">
          No matching users found.
        </p>

        <div v-else class="users-list">
          <template v-for="(user, index) in users" :key="user.uid">
            <m3e-divider v-if="index > 0" />
            <div class="user-row">
              <div class="user-identity">
                <m3e-avatar class="user-avatar">
                  {{ getAvatarInitial(user) }}
                </m3e-avatar>
                <div class="user-text">
                  <div class="user-name-line">
                    <span class="user-display-name">
                      {{ user.display_name || user.username }}
                    </span>
                    <span v-if="isSelf(user)" class="status-pill">You</span>
                    <span v-if="user.is_admin" class="status-pill status-pill--ok">Admin</span>
                    <span v-if="!user.is_active" class="status-pill status-pill--warn">
                      Inactive
                    </span>
                    <span v-if="!user.email_verified" class="status-pill status-pill--warn">
                      Unverified
                    </span>
                  </div>
                  <div class="user-meta">
                    @{{ user.username }} · {{ user.email }}
                  </div>
                </div>
              </div>

              <div class="user-controls">
                <m3e-button
                  v-if="!user.email_verified"
                  :disabled="busyUid === user.uid"
                  variant="tonal"
                  @click="verifyUserEmail(user)"
                >
                  <m3e-icon slot="icon" name="mark_email_read" />
                  Verify email
                </m3e-button>

                <label class="inline-switch">
                  <span class="inline-switch-label">Admin</span>
                  <m3e-switch
                    :aria-label="`Admin privileges for ${user.username}`"
                    :checked="user.is_admin"
                    :disabled="isControlDisabled(user)"
                    icons="selected"
                    @change="toggleUserFlag(user, 'is_admin', $event)"
                  />
                </label>

                <label class="inline-switch">
                  <span class="inline-switch-label">Active</span>
                  <m3e-switch
                    :aria-label="`Account active status for ${user.username}`"
                    :checked="user.is_active"
                    :disabled="isControlDisabled(user)"
                    icons="selected"
                    @change="toggleUserFlag(user, 'is_active', $event)"
                  />
                </label>
              </div>
            </div>
          </template>
        </div>
      </div>
    </m3e-card>
  </div>
</template>

<script setup lang="ts">
import type { M3eSwitchElement } from '@m3e/web/switch'
import type { AdminUser, AdminUserUpdate } from '@/types/admin'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, ref } from 'vue'
import { adminService } from '@/services/admin'
import { useAuthStore } from '@/stores/auth'

const authStore = useAuthStore()

const users = ref<AdminUser[]>([])
const searchQuery = ref('')
const loading = ref(false)
const loadedOnce = ref(false)
const busyUid = ref<string | null>(null)
const errorMessage = ref('')

const activeAdminCount = computed(
  () => users.value.filter((u) => u.is_admin && u.is_active).length,
)

function isSelf(user: AdminUser): boolean {
  return user.uid === authStore.user?.uid
}

function isLastActiveAdmin(user: AdminUser): boolean {
  return user.is_admin && user.is_active && activeAdminCount.value <= 1
}

function isControlDisabled(user: AdminUser): boolean {
  return busyUid.value === user.uid || isSelf(user) || isLastActiveAdmin(user)
}

function getAvatarInitial(user: AdminUser): string {
  const label = (user.display_name || user.username || '?').trim()
  return label.charAt(0).toUpperCase() || '?'
}

async function loadUsers(): Promise<void> {
  if (loading.value) return
  loading.value = true
  errorMessage.value = ''
  try {
    const res = await adminService.listUsers(searchQuery.value)
    users.value = res.users
    loadedOnce.value = true
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to load users'
  } finally {
    loading.value = false
  }
}

async function ensureLoaded(): Promise<void> {
  if (!loadedOnce.value) {
    await loadUsers()
  }
}

function clearSearch(): void {
  searchQuery.value = ''
  void loadUsers()
}

async function applyUserUpdate(
  user: AdminUser,
  payload: AdminUserUpdate,
  successMessage: string,
): Promise<void> {
  if (busyUid.value) return
  busyUid.value = user.uid
  errorMessage.value = ''
  try {
    const updated = await adminService.updateUser(user.uid, payload)
    users.value = users.value.map((item) => (item.uid === updated.uid ? updated : item))
    M3eSnackbar.open(successMessage, { duration: 3500 })
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to update user'
    await loadUsers()
  } finally {
    busyUid.value = null
  }
}

function toggleUserFlag(
  user: AdminUser,
  field: 'is_admin' | 'is_active',
  event: Event,
): void {
  const target = event.target as M3eSwitchElement | null
  if (!target) return
  const checked = Boolean(target.checked)
  const label =
    field === 'is_admin'
      ? checked
        ? `Granted admin access to @${user.username}`
        : `Removed admin access from @${user.username}`
      : checked
        ? `Activated @${user.username}`
        : `Deactivated @${user.username}`
  void applyUserUpdate(user, { [field]: checked }, label)
}

function verifyUserEmail(user: AdminUser): void {
  void applyUserUpdate(
    user,
    { email_verified: true },
    `Marked @${user.username}'s email as verified`,
  )
}

defineExpose({ ensureLoaded, loadUsers })
</script>

<style scoped src="./admin-shared.css"></style>
<style scoped>
.search-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem;
}

.search-input {
  flex: 1 1 16rem;
}

.state-center {
  display: flex;
  justify-content: center;
  padding-block: 1.5rem;
}

.empty-state {
  margin: 0;
  padding-block: 1rem;
  color: var(--md-sys-color-on-surface-variant);
  text-align: center;
}

.users-list {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.user-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  padding-block: 0.25rem;
}

.user-identity {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  min-width: 0;
  flex: 1 1 15rem;
}

.user-avatar {
  --m3e-avatar-color: var(--md-sys-color-primary-container);
  --m3e-avatar-label-color: var(--md-sys-color-on-primary-container);
  flex-shrink: 0;
}

.user-text {
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
  min-width: 0;
}

.user-name-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.375rem;
}

.user-display-name {
  font-weight: 500;
}

.user-meta {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-small-font-size);
  overflow: hidden;
  text-overflow: ellipsis;
}

.user-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 1rem;
}

.inline-switch {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
}

.inline-switch-label {
  font-size: var(--md-sys-typescale-body-small-font-size);
  color: var(--md-sys-color-on-surface-variant);
}
</style>
