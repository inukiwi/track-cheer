<template>
  <section class="profile-page">
    <div v-if="loading" class="state-center">
      <m3e-loading-indicator />
    </div>

    <m3e-card v-else-if="errorMessage || !profile" variant="outlined">
      <div slot="content" class="state-card">
        <m3e-icon name="person_off" />
        <m3e-heading level="1" size="medium" variant="title">User not found</m3e-heading>
        <p class="state-message">{{ errorMessage || 'Unable to load user profile' }}</p>
        <div class="state-actions">
          <m3e-button variant="tonal" @click="reloadProfile">Retry</m3e-button>
          <m3e-button v-if="authStore.isAuthenticated" variant="text" @click="goHome">
            Back to races
          </m3e-button>
        </div>
      </div>
    </m3e-card>

    <template v-else>
      <m3e-card class="profile-header-card" variant="outlined">
        <div slot="content" class="profile-header">
          <div class="profile-identity">
            <m3e-avatar class="profile-avatar">{{ initials }}</m3e-avatar>
            <div class="profile-identity-text">
              <m3e-heading level="1" size="small" variant="headline">
                {{ displayName }}
              </m3e-heading>
              <p class="profile-meta">
                @{{ profile.username }} · {{ subscriberCountLabel }}
              </p>
            </div>
          </div>

          <div class="profile-actions">
            <m3e-button
              v-if="profile.is_self"
              variant="tonal"
              @click="copyProfileLink"
            >
              <m3e-icon slot="icon" name="share" />
              Copy profile link
            </m3e-button>

            <template v-else-if="authStore.isAuthenticated">
              <m3e-button
                :disabled="togglingSubscription"
                :variant="profile.is_subscribed ? 'tonal' : 'filled'"
                @click="toggleSubscription"
              >
                <m3e-icon
                  slot="icon"
                  :name="profile.is_subscribed ? 'notifications_active' : 'notifications'"
                />
                {{ subscriptionButtonLabel }}
              </m3e-button>

              <m3e-icon-button
                v-if="profile.is_subscribed"
                id="profile-notif-settings-btn"
                aria-label="Notification preferences"
                @click="goToSubscriptions"
              >
                <m3e-icon name="tune" />
              </m3e-icon-button>
              <m3e-tooltip
                v-if="profile.is_subscribed"
                for="profile-notif-settings-btn"
                position="below"
              >
                Notification preferences
              </m3e-tooltip>
            </template>

            <m3e-button v-else variant="filled" @click="goToLogin">
              <m3e-icon slot="icon" name="notifications" />
              Sign in to subscribe
            </m3e-button>
          </div>
        </div>
      </m3e-card>

      <div class="section-header">
        <m3e-heading level="2" size="medium" variant="title">Races</m3e-heading>
      </div>

      <m3e-card v-if="profile.races.length === 0" variant="outlined">
        <div slot="content" class="state-card">
          <m3e-icon name="directions_run" />
          <m3e-heading level="3" size="small" variant="title">No races yet</m3e-heading>
          <p class="state-message">
            {{
              profile.is_self
                ? 'Create a race on the Home page to share live progress.'
                : `${displayName} hasn't posted any races yet.`
            }}
          </p>
        </div>
      </m3e-card>

      <m3e-card v-else variant="outlined">
        <m3e-action-list>
          <template v-for="(race, index) in profile.races" :key="race.uid">
            <m3e-list-action @click="openRace(race)">
              <m3e-icon slot="leading" :name="statusIcon(race.status)" />
              {{ race.name }}
              <span v-if="formatRaceMeta(race)" slot="supporting-text">
                {{ formatRaceMeta(race) }}
              </span>
              <m3e-chip slot="trailing">{{ formatStatus(race.status) }}</m3e-chip>
            </m3e-list-action>
            <m3e-divider v-if="index < profile.races.length - 1" inset />
          </template>
        </m3e-action-list>
      </m3e-card>
    </template>
  </section>
</template>

<script setup lang="ts">
import type { PublicUserProfile } from '@/types/auth'
import type { Race, RaceStatus } from '@/types/race'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { raceService } from '@/services/race'
import { userService } from '@/services/user'
import { useAuthStore } from '@/stores/auth'
import { formatScheduledStart, getRaceRoute } from '@/utils/race'
import {
  formatUsernameForUrl,
  getUserDisplayName,
  getUserInitials,
} from '@/utils/user'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const profile = ref<PublicUserProfile | null>(null)
const loading = ref(true)
const errorMessage = ref('')
const togglingSubscription = ref(false)
let loadSequence = 0

const rawUsername = computed(() =>
  typeof route.params.username === 'string' ? route.params.username : '',
)

const displayName = computed(() => getUserDisplayName(profile.value))
const initials = computed(() => getUserInitials(profile.value))

const subscriberCountLabel = computed(() => {
  const count = profile.value?.subscriber_count ?? 0
  return count === 1 ? '1 subscriber' : `${count} subscribers`
})

const subscriptionButtonLabel = computed(() => {
  if (!profile.value) return 'Subscribe'
  if (togglingSubscription.value) {
    return profile.value.is_subscribed ? 'Updating…' : 'Subscribing…'
  }
  return profile.value.is_subscribed ? 'Subscribed' : 'Subscribe'
})

async function loadProfile(username: string): Promise<void> {
  const seq = ++loadSequence
  const trimmed = username.trim()
  if (!trimmed) {
    loading.value = false
    profile.value = null
    errorMessage.value = 'Invalid user link'
    return
  }

  loading.value = true
  errorMessage.value = ''

  try {
    const data = await userService.getPublicProfile(trimmed, authStore.isAuthenticated)
    if (seq !== loadSequence) return

    const canonical = formatUsernameForUrl(data.username)
    if (username !== canonical) {
      await router.replace({
        name: 'user-profile',
        params: { username: canonical },
        query: route.query,
        hash: route.hash,
      })
    }

    profile.value = data
  } catch (err) {
    if (seq !== loadSequence) return
    profile.value = null
    errorMessage.value = err instanceof Error ? err.message : 'Unable to load user profile'
  } finally {
    if (seq === loadSequence) {
      loading.value = false
    }
  }
}

watch(
  [rawUsername, () => authStore.isAuthenticated],
  ([username]) => {
    void loadProfile(username)
  },
  { immediate: true },
)

function reloadProfile(): void {
  void loadProfile(rawUsername.value)
}

function goHome(): void {
  void router.push('/')
}

function goToSubscriptions(): void {
  void router.push({ name: 'subscriptions' })
}

function goToLogin(): void {
  void router.push({
    name: 'login',
    query: { redirect: route.fullPath },
  })
}

async function copyProfileLink(): Promise<void> {
  try {
    await navigator.clipboard.writeText(window.location.href)
    M3eSnackbar.open('Profile link copied', { duration: 3000 })
  } catch {
    M3eSnackbar.open('Unable to copy link', { duration: 3000 })
  }
}

async function toggleSubscription(): Promise<void> {
  if (!profile.value || togglingSubscription.value || profile.value.is_self) return
  togglingSubscription.value = true
  const target = profile.value

  try {
    if (target.is_subscribed) {
      await userService.unsubscribeFromUser(target.username)
      profile.value = {
        ...target,
        is_subscribed: false,
        subscriber_count: Math.max(0, target.subscriber_count - 1),
      }
      M3eSnackbar.open(`Unsubscribed from ${displayName.value}`, { duration: 3500 })
    } else {
      await userService.subscribeToUser(target.username)
      profile.value = {
        ...target,
        is_subscribed: true,
        subscriber_count: target.subscriber_count + 1,
      }
      M3eSnackbar.open(`Subscribed to ${displayName.value}`, 'Preferences', {
        duration: 4500,
        actionCallback: () => goToSubscriptions(),
      })
    }
  } catch (err) {
    M3eSnackbar.open(
      err instanceof Error ? err.message : 'Unable to update subscription',
      { duration: 4000 },
    )
  } finally {
    togglingSubscription.value = false
  }
}

function openRace(race: Race): void {
  void router.push(getRaceRoute(race, profile.value?.username))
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
.profile-page {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.profile-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
}

.profile-identity {
  display: flex;
  align-items: center;
  gap: 1rem;
  min-width: 0;
}

.profile-avatar {
  --m3e-avatar-size: 3.25rem;
  --m3e-avatar-color: var(--md-sys-color-primary-container);
  --m3e-avatar-label-color: var(--md-sys-color-on-primary-container);
  flex: none;
}

.profile-identity-text {
  min-width: 0;
}

.profile-meta {
  margin: 0.25rem 0 0;
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-medium-font-size);
}

.profile-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.section-header {
  margin-top: 0.25rem;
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

.state-actions {
  display: flex;
  gap: 0.5rem;
}
</style>
