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
        <div slot="content" class="profile-header-content">
          <div class="profile-header">
            <div class="profile-identity">
              <UserAvatar
                id="profile-avatar"
                :active="Boolean(activeSession)"
                :aria-label="activeSessionAvatarLabel"
                :initials="initials"
                size="3.25rem"
                :to="activeSessionRoute"
              />
              <m3e-tooltip v-if="activeSession" for="profile-avatar" position="below">
                {{ activeSessionAvatarLabel }}
              </m3e-tooltip>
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
                <SubscriptionControl
                  default-scope="races"
                  :display-name="displayName"
                  :is-subscribed="profile.is_subscribed"
                  :subscribe-practice="profile.subscribe_practice"
                  :subscribe-races="profile.subscribe_races"
                  :username="profile.username"
                  @updated="handleSubscriptionUpdated"
                />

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

          <router-link
            v-if="activeSession && activeSessionRoute"
            class="active-session-link"
            :to="activeSessionRoute"
          >
            <m3e-icon name="directions_run" />
            <span class="active-session-text">
              <span class="active-session-badge">Live now</span>
              <span class="active-session-name">{{ activeSession.name }}</span>
            </span>
            <span class="active-session-cta">
              Watch live
              <m3e-icon name="arrow_forward" />
            </span>
          </router-link>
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
import type { SubscriptionControlState } from '@/components/SubscriptionControl.vue'
import SubscriptionControl from '@/components/SubscriptionControl.vue'
import UserAvatar from '@/components/UserAvatar.vue'
import { raceService } from '@/services/race'
import { userService } from '@/services/user'
import { useAuthStore } from '@/stores/auth'
import { formatScheduledStart, getRaceRoute } from '@/utils/race'
import {
  formatUsernameForUrl,
  getActiveSessionFromProfile,
  getUserDisplayName,
  getUserInitials,
} from '@/utils/user'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const profile = ref<PublicUserProfile | null>(null)
const loading = ref(true)
const errorMessage = ref('')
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

const activeSession = computed(() => getActiveSessionFromProfile(profile.value))

const activeSessionRoute = computed(() => {
  if (!activeSession.value) return null
  return getRaceRoute(
    {
      uid: activeSession.value.uid,
      slug: activeSession.value.slug,
      username: profile.value?.username,
    },
    profile.value?.username,
  )
})

const activeSessionAvatarLabel = computed(() => {
  if (!activeSession.value) return undefined
  return `Live now: ${activeSession.value.name}`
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

function handleSubscriptionUpdated(next: SubscriptionControlState): void {
  if (!profile.value) return
  const wasSubscribed = profile.value.is_subscribed
  const delta = next.is_subscribed === wasSubscribed ? 0 : next.is_subscribed ? 1 : -1
  profile.value = {
    ...profile.value,
    is_subscribed: next.is_subscribed,
    subscribe_races: next.subscribe_races,
    subscribe_practice: next.subscribe_practice,
    subscriber_count: Math.max(0, profile.value.subscriber_count + delta),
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

.profile-header-content {
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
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

.active-session-link {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  padding: 0.625rem 0.875rem;
  border-radius: var(--md-sys-shape-corner-medium);
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
  text-decoration: none;
  transition: background-color var(--md-sys-motion-duration-short3)
    var(--md-sys-motion-easing-standard);
}

.active-session-link:hover {
  background-color: color-mix(
    in srgb,
    var(--md-sys-color-primary-container) 92%,
    var(--md-sys-color-on-primary-container)
  );
}

.active-session-link:focus-visible {
  outline: 2px solid var(--md-sys-color-primary);
  outline-offset: 2px;
}

.active-session-text {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.375rem;
  flex: 1 1 auto;
  min-width: 0;
}

.active-session-badge {
  font-size: var(--md-sys-typescale-label-medium-font-size);
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.active-session-name {
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.active-session-cta {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  flex: none;
  font-size: var(--md-sys-typescale-label-large-font-size);
  font-weight: 600;
}

@media (prefers-reduced-motion: reduce) {
  .active-session-link {
    transition: none;
  }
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
