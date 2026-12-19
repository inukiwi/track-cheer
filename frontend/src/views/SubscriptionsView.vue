<template>
  <section class="subscriptions-page">
    <div class="section-header">
      <m3e-heading level="1" size="small" variant="headline">Subscriptions</m3e-heading>
    </div>

    <div v-if="loading" class="state-center">
      <m3e-loading-indicator />
    </div>

    <m3e-card v-else-if="errorMessage" variant="outlined">
      <div slot="content" class="state-card">
        <p class="state-message">{{ errorMessage }}</p>
        <m3e-button variant="tonal" @click="loadAll">Retry</m3e-button>
      </div>
    </m3e-card>

    <template v-else>
      <m3e-card variant="outlined">
        <div slot="content" class="card-section">
          <div>
            <m3e-heading level="2" size="medium" variant="title">
              Notification Preferences
            </m3e-heading>
            <p class="section-subtitle">
              Choose how and when you receive alerts for users you follow.
            </p>
          </div>

          <div v-if="preferences" class="prefs-list">
            <div class="pref-row">
              <div class="pref-text">
                <span class="pref-label">Email notifications</span>
                <span class="pref-support">
                  {{
                    emailAvailable
                      ? `Send race alerts to ${authStore.user?.email || 'your account email'}`
                      : 'Email delivery is disabled on this server'
                  }}
                </span>
              </div>
              <m3e-switch
                aria-label="Email notifications"
                :checked="preferences.notify_email"
                :disabled="savingPreference || !emailAvailable"
                icons="selected"
                @change="handleTogglePreference('notify_email', $event)"
              />
            </div>

            <m3e-divider />

            <div class="pref-block">
              <div class="pref-row">
                <div class="pref-text">
                  <span class="pref-label">Web Push notifications</span>
                  <span class="pref-support">
                    {{
                      webpushAvailable
                        ? 'Receive instant browser alerts even when Track & Cheer is closed'
                        : 'Web Push is disabled on this server'
                    }}
                  </span>
                </div>
                <m3e-switch
                  aria-label="Web Push notifications"
                  :checked="preferences.notify_web_push"
                  :disabled="savingPreference || pushActionBusy || !webpushAvailable"
                  icons="selected"
                  @change="handleToggleWebPush($event)"
                />
              </div>

              <div v-if="webpushAvailable" class="push-browser-panel">
                <m3e-callout v-if="!pushSupported" variant="secondary">
                  <m3e-icon slot="icon" name="info" />
                  <span slot="label">Browser push unavailable</span>
                  Web Push requires a modern browser on HTTPS (or localhost).
                </m3e-callout>

                <m3e-callout v-else-if="notificationPermission === 'denied'" variant="error">
                  <m3e-icon slot="icon" name="notifications_off" />
                  <span slot="label">Browser notifications blocked</span>
                  Allow notifications for this site in your browser settings to use Web Push on this
                  device.
                </m3e-callout>

                <div v-else class="push-device-status">
                  <span class="push-device-status-text">
                    <m3e-icon
                      :name="currentBrowserEndpoint ? 'notifications_active' : 'devices'"
                    />
                    {{
                      currentBrowserEndpoint
                        ? 'This browser is registered for push alerts'
                        : 'This browser is not registered yet'
                    }}
                  </span>
                  <m3e-button
                    v-if="!currentBrowserEndpoint"
                    :disabled="pushActionBusy"
                    variant="tonal"
                    @click="enablePushOnThisBrowser"
                  >
                    {{ pushActionBusy ? 'Enabling…' : 'Enable on this browser' }}
                  </m3e-button>
                  <m3e-button
                    v-else
                    :disabled="pushActionBusy"
                    variant="text"
                    @click="disablePushOnThisBrowser"
                  >
                    {{ pushActionBusy ? 'Removing…' : 'Disable on this browser' }}
                  </m3e-button>
                </div>

                <div v-if="pushDevices.length > 0" class="push-devices-list">
                  <span class="push-devices-heading">
                    Registered browsers ({{ pushDevices.length }})
                  </span>
                  <m3e-list class="compact-list">
                    <template v-for="(device, idx) in pushDevices" :key="device.uid">
                      <m3e-list-item>
                        <m3e-icon slot="leading" name="devices" />
                        {{ formatPushDeviceLabel(device.user_agent) }}
                        <span slot="supporting-text">
                          {{ formatDeviceMeta(device) }}
                        </span>
                        <m3e-icon-button
                          slot="trailing"
                          aria-label="Remove registered browser"
                          :disabled="pushActionBusy"
                          @click="removePushDevice(device)"
                        >
                          <m3e-icon name="delete" />
                        </m3e-icon-button>
                      </m3e-list-item>
                      <m3e-divider v-if="idx < pushDevices.length - 1" inset />
                    </template>
                  </m3e-list>
                </div>
              </div>
            </div>

            <m3e-divider />

            <div class="pref-row">
              <div class="pref-text">
                <span class="pref-label">Race about to start</span>
                <span class="pref-support">
                  About {{ configStore.preraceNotificationMinutes }} minutes before a scheduled start
                </span>
              </div>
              <m3e-switch
                aria-label="Race about to start notifications"
                :checked="preferences.notify_race_starting_soon"
                :disabled="savingPreference"
                icons="selected"
                @change="handleTogglePreference('notify_race_starting_soon', $event)"
              />
            </div>

            <m3e-divider />

            <div class="pref-row">
              <div class="pref-text">
                <span class="pref-label">Race has started</span>
                <span class="pref-support">As soon as a followed user's race goes live</span>
              </div>
              <m3e-switch
                aria-label="Race has started notifications"
                :checked="preferences.notify_race_started"
                :disabled="savingPreference"
                icons="selected"
                @change="handleTogglePreference('notify_race_started', $event)"
              />
            </div>
          </div>

          <m3e-callout v-if="deliveryWarningMessage" variant="secondary">
            <m3e-icon slot="icon" name="info" />
            <span slot="label">Notifications paused</span>
            {{ deliveryWarningMessage }}
          </m3e-callout>
        </div>
      </m3e-card>

      <div class="section-header">
        <m3e-heading level="2" size="medium" variant="title">Subscribed Users</m3e-heading>
      </div>

      <m3e-card v-if="subscriptions.length === 0" variant="outlined">
        <div slot="content" class="state-card">
          <m3e-icon name="person_add" />
          <m3e-heading level="3" size="small" variant="title">No subscriptions yet</m3e-heading>
          <p class="state-message">
            Visit any user's profile page or click their name on a race page to subscribe.
          </p>
        </div>
      </m3e-card>

      <m3e-card v-else variant="outlined">
        <m3e-action-list class="subscription-list">
          <template v-for="(sub, index) in subscriptions" :key="sub.user_uid">
            <div class="subscription-row">
              <m3e-list-action class="subscription-row-action" @click="openUserProfile(sub)">
                <UserAvatar
                  slot="leading"
                  :active="Boolean(sub.live_race)"
                  :initials="getUserInitials(sub)"
                />
                {{ getUserDisplayName(sub) }}
                <span slot="supporting-text">
                  {{ formatSubscriptionMeta(sub) }}
                </span>
              </m3e-list-action>

              <div class="subscription-row-trailing">
                <m3e-filter-chip-set
                  aria-label="Notification scopes"
                  class="subscription-scope-chips"
                  multi
                >
                  <m3e-filter-chip
                    :disabled="updatingSubscriptionUid === sub.user_uid || unsubscribingUid === sub.user_uid"
                    :selected="sub.subscribe_races"
                    value="races"
                    @change="handleToggleScopeChip(sub, 'races', $event)"
                  >
                    Races
                  </m3e-filter-chip>
                  <m3e-filter-chip
                    :disabled="updatingSubscriptionUid === sub.user_uid || unsubscribingUid === sub.user_uid"
                    :selected="sub.subscribe_practice"
                    value="practice"
                    @change="handleToggleScopeChip(sub, 'practice', $event)"
                  >
                    Practice
                  </m3e-filter-chip>
                </m3e-filter-chip-set>

                <m3e-button
                  v-if="sub.live_race"
                  variant="tonal"
                  @click="openLiveRace(sub)"
                >
                  <m3e-icon
                    slot="icon"
                    :name="sub.live_race.session_type === 'practice' ? 'bolt' : 'directions_run'"
                  />
                  {{ sub.live_race.session_type === 'practice' ? 'Live practice' : 'Live' }}
                </m3e-button>

                <m3e-icon-button
                  :id="unsubscribeBtnId(sub.user_uid)"
                  :aria-label="`Unsubscribe from ${getUserDisplayName(sub)}`"
                  :disabled="unsubscribingUid === sub.user_uid"
                  @click="handleUnsubscribe(sub)"
                >
                  <m3e-icon name="notifications_off" />
                </m3e-icon-button>
                <m3e-tooltip :for="unsubscribeBtnId(sub.user_uid)" position="before">
                  Unsubscribe
                </m3e-tooltip>
              </div>
            </div>
            <m3e-divider v-if="index < subscriptions.length - 1" inset />
          </template>
        </m3e-action-list>
      </m3e-card>
    </template>
  </section>
</template>

<script setup lang="ts">
import type { M3eFilterChipElement } from '@m3e/web/chips'
import type { M3eSwitchElement } from '@m3e/web/switch'
import type {
  NotificationPreferences,
  NotificationPreferencesUpdate,
  PushSubscriptionRecord,
  SubscriptionPreferencesPayload,
  UserSubscription,
} from '@/types/auth'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import UserAvatar from '@/components/UserAvatar.vue'
import { userService } from '@/services/user'
import { useAuthStore } from '@/stores/auth'
import { useConfigStore } from '@/stores/config'
import { usePushPromptStore } from '@/stores/pushPrompt'
import { formatScheduledStart, getRaceRoute } from '@/utils/race'
import {
  getUserDisplayName,
  getUserInitials,
  getUserProfileRoute,
} from '@/utils/user'
import type { PushPermissionState } from '@/utils/webPush'
import {
  formatPushDeviceLabel,
  getCurrentBrowserPushSubscription,
  getNotificationPermission,
  isEndpointRegistered,
  isWebPushSupported,
  subscribeBrowserToPush,
  unsubscribeBrowserFromPush,
} from '@/utils/webPush'

type BooleanPrefKey = keyof NotificationPreferencesUpdate

const router = useRouter()
const authStore = useAuthStore()
const configStore = useConfigStore()
const pushPromptStore = usePushPromptStore()

const loading = ref(true)
const errorMessage = ref('')
const savingPreference = ref(false)
const pushActionBusy = ref(false)
const unsubscribingUid = ref<string | null>(null)
const updatingSubscriptionUid = ref<string | null>(null)

const preferences = ref<NotificationPreferences | null>(null)
const subscriptions = ref<UserSubscription[]>([])
const pushDevices = ref<PushSubscriptionRecord[]>([])
const currentBrowserEndpoint = ref<string | null>(null)
const notificationPermission = ref<PushPermissionState>(
  getNotificationPermission(),
)

const pushSupported = isWebPushSupported()
const emailAvailable = computed(() => configStore.emailEnabled === true)
const webpushAvailable = computed(
  () => configStore.webpushEnabled === true && Boolean(configStore.vapidPublicKey),
)

const deliveryWarningMessage = computed(() => {
  if (!preferences.value || subscriptions.value.length === 0) return ''
  const hasRaceSubscriptions = subscriptions.value.some((sub) => sub.subscribe_races)
  const hasChannel =
    (emailAvailable.value && preferences.value.notify_email) ||
    (webpushAvailable.value && preferences.value.notify_web_push && pushDevices.value.length > 0)
  const hasEvent =
    preferences.value.notify_race_starting_soon || preferences.value.notify_race_started

  if (hasRaceSubscriptions && !hasEvent) {
    return 'Enable at least one race alert trigger ("Race about to start" or "Race has started") to receive race notifications.'
  }
  if (!hasChannel) {
    if (webpushAvailable.value && preferences.value.notify_web_push && pushDevices.value.length === 0) {
      return 'Enable push notifications on this browser (or enable Email notifications) to receive alerts.'
    }
    if (emailAvailable.value || webpushAvailable.value) {
      return 'Enable Email or push notifications above to receive notifications for your subscribed users.'
    }
  }
  return ''
})

onMounted(() => {
  void loadAll()
})

async function loadAll(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  try {
    await configStore.loadConfig()
    const [prefs, subs, devices, browserSub] = await Promise.all([
      userService.getNotificationPreferences(),
      userService.listSubscriptions(),
      userService.listPushSubscriptions(),
      getCurrentBrowserPushSubscription(),
    ])
    preferences.value = prefs
    subscriptions.value = subs
    pushDevices.value = devices
    const registeredEndpoints = devices.map((device) => device.endpoint)
    currentBrowserEndpoint.value = isEndpointRegistered(browserSub?.endpoint, registeredEndpoints)
      ? browserSub!.endpoint
      : null
    notificationPermission.value = getNotificationPermission()
    pushPromptStore.syncFromSubscriptionsView({
      notifyWebPush: prefs.notify_web_push,
      hasSubscriptions: subs.length > 0,
      registeredEndpoints,
      currentBrowserEndpoint: currentBrowserEndpoint.value,
    })
  } catch (err) {
    errorMessage.value =
      err instanceof Error ? err.message : 'Unable to load subscriptions and preferences'
  } finally {
    loading.value = false
  }
}

async function handleTogglePreference(key: BooleanPrefKey, event: Event): Promise<void> {
  if (!preferences.value || savingPreference.value) return
  const switchEl = event.currentTarget as M3eSwitchElement | null
  if (!switchEl) return

  const nextValue = Boolean(switchEl.checked)
  const prevValue = preferences.value[key]
  if (nextValue === prevValue) return

  savingPreference.value = true
  preferences.value = { ...preferences.value, [key]: nextValue }

  try {
    preferences.value = await userService.updateNotificationPreferences({ [key]: nextValue })
  } catch (err) {
    preferences.value = { ...preferences.value, [key]: prevValue }
    switchEl.checked = prevValue
    M3eSnackbar.open(
      err instanceof Error ? err.message : 'Unable to update notification preference',
      { duration: 4000 },
    )
  } finally {
    savingPreference.value = false
  }
}

async function registerCurrentBrowserPush(): Promise<string> {
  const vapidKey = configStore.vapidPublicKey
  if (!vapidKey) {
    throw new Error('Server Web Push key is not configured')
  }
  const payload = await subscribeBrowserToPush(vapidKey)
  notificationPermission.value = getNotificationPermission()
  const saved = await userService.registerPushSubscription({
    ...payload,
    user_agent: navigator.userAgent,
  })
  currentBrowserEndpoint.value = saved.endpoint
  pushDevices.value = [
    saved,
    ...pushDevices.value.filter((device) => device.uid !== saved.uid && device.endpoint !== saved.endpoint),
  ]
  return saved.endpoint
}

async function handleToggleWebPush(event: Event): Promise<void> {
  if (!preferences.value || savingPreference.value || pushActionBusy.value) return
  const switchEl = event.currentTarget as M3eSwitchElement | null
  if (!switchEl) return

  const nextValue = Boolean(switchEl.checked)
  const prevValue = preferences.value.notify_web_push
  if (nextValue === prevValue) return

  savingPreference.value = true
  try {
    let registeredEndpoint: string | null = null
    if (nextValue && !currentBrowserEndpoint.value && pushSupported && notificationPermission.value !== 'denied') {
      pushActionBusy.value = true
      registeredEndpoint = await registerCurrentBrowserPush()
    }
    preferences.value = await userService.updateNotificationPreferences({
      notify_web_push: nextValue,
    })
    if (registeredEndpoint) {
      pushPromptStore.markEnabledFromSettings(
        registeredEndpoint,
        preferences.value.notify_web_push,
      )
    } else {
      pushPromptStore.syncNotifyWebPush(preferences.value.notify_web_push)
    }
  } catch (err) {
    notificationPermission.value = getNotificationPermission()
    if (preferences.value) {
      preferences.value = { ...preferences.value, notify_web_push: prevValue }
    }
    switchEl.checked = prevValue
    M3eSnackbar.open(
      err instanceof Error ? err.message : 'Unable to update Web Push setting',
      { duration: 4500 },
    )
  } finally {
    pushActionBusy.value = false
    savingPreference.value = false
  }
}

async function enablePushOnThisBrowser(): Promise<void> {
  if (pushActionBusy.value) return
  pushActionBusy.value = true
  try {
    const savedEndpoint = await registerCurrentBrowserPush()
    if (preferences.value && !preferences.value.notify_web_push) {
      preferences.value = await userService.updateNotificationPreferences({
        notify_web_push: true,
      })
    } else if (preferences.value) {
      preferences.value = {
        ...preferences.value,
        push_subscription_count: pushDevices.value.length,
      }
    }
    pushPromptStore.markEnabledFromSettings(
      savedEndpoint,
      preferences.value?.notify_web_push ?? true,
    )
    M3eSnackbar.open('Push notifications enabled on this browser', { duration: 3500 })
  } catch (err) {
    notificationPermission.value = getNotificationPermission()
    M3eSnackbar.open(
      err instanceof Error ? err.message : 'Unable to enable push notifications on this browser',
      { duration: 4500 },
    )
  } finally {
    pushActionBusy.value = false
  }
}

async function disablePushOnThisBrowser(): Promise<void> {
  if (pushActionBusy.value) return
  pushActionBusy.value = true
  try {
    const endpoint = await unsubscribeBrowserFromPush()
    if (endpoint) {
      await userService.unregisterPushEndpoint(endpoint)
      pushDevices.value = pushDevices.value.filter((device) => device.endpoint !== endpoint)
    }
    currentBrowserEndpoint.value = null
    if (preferences.value) {
      preferences.value = {
        ...preferences.value,
        push_subscription_count: pushDevices.value.length,
      }
    }
    pushPromptStore.markDisabledOnCurrentBrowser(endpoint)
    M3eSnackbar.open('Web Push removed from this browser', { duration: 3500 })
  } catch (err) {
    M3eSnackbar.open(
      err instanceof Error ? err.message : 'Unable to remove browser push subscription',
      { duration: 4000 },
    )
  } finally {
    pushActionBusy.value = false
  }
}

async function removePushDevice(device: PushSubscriptionRecord): Promise<void> {
  if (pushActionBusy.value) return
  pushActionBusy.value = true
  const prevCurrentEndpoint = currentBrowserEndpoint.value
  try {
    if (device.endpoint === prevCurrentEndpoint) {
      await unsubscribeBrowserFromPush().catch(() => null)
      currentBrowserEndpoint.value = null
    }
    await userService.deletePushSubscription(device.uid)
    pushDevices.value = pushDevices.value.filter((item) => item.uid !== device.uid)
    if (preferences.value) {
      preferences.value = {
        ...preferences.value,
        push_subscription_count: pushDevices.value.length,
      }
    }
    if (device.endpoint === prevCurrentEndpoint) {
      pushPromptStore.markDisabledOnCurrentBrowser(device.endpoint)
    } else {
      pushPromptStore.syncRegisteredEndpoints(pushDevices.value.map((item) => item.endpoint))
    }
    M3eSnackbar.open('Browser removed', { duration: 3000 })
  } catch (err) {
    M3eSnackbar.open(
      err instanceof Error ? err.message : 'Unable to remove browser device',
      { duration: 4000 },
    )
  } finally {
    pushActionBusy.value = false
  }
}

async function handleToggleScopeChip(
  sub: UserSubscription,
  scope: 'races' | 'practice',
  event: Event,
): Promise<void> {
  if (updatingSubscriptionUid.value || unsubscribingUid.value) return
  const chip = event.currentTarget as M3eFilterChipElement | null
  if (!chip) return

  const nextSelected = Boolean(chip.selected)
  const nextRaces = scope === 'races' ? nextSelected : sub.subscribe_races
  const nextPractice = scope === 'practice' ? nextSelected : sub.subscribe_practice

  if (!nextRaces && !nextPractice) {
    await handleUnsubscribe(sub)
    return
  }

  updatingSubscriptionUid.value = sub.user_uid
  try {
    const updated = await userService.updateSubscription(sub.username, {
      subscribe_races: nextRaces,
      subscribe_practice: nextPractice,
    })
    subscriptions.value = subscriptions.value.map((item) =>
      item.user_uid === sub.user_uid ? updated : item,
    )
  } catch (err) {
    chip.selected = scope === 'races' ? sub.subscribe_races : sub.subscribe_practice
    M3eSnackbar.open(
      err instanceof Error ? err.message : 'Unable to update subscription',
      { duration: 4000 },
    )
  } finally {
    updatingSubscriptionUid.value = null
  }
}

async function handleUnsubscribe(sub: UserSubscription): Promise<void> {
  if (unsubscribingUid.value) return
  unsubscribingUid.value = sub.user_uid
  const previousPrefs: SubscriptionPreferencesPayload = {
    subscribe_races: sub.subscribe_races,
    subscribe_practice: sub.subscribe_practice,
  }
  try {
    await userService.unsubscribeFromUser(sub.username)
    subscriptions.value = subscriptions.value.filter((item) => item.user_uid !== sub.user_uid)
    pushPromptStore.syncHasSubscriptions(subscriptions.value.length > 0)
    M3eSnackbar.open(`Unsubscribed from ${getUserDisplayName(sub)}`, 'Undo', {
      duration: 4500,
      actionCallback: () => {
        void undoUnsubscribe(sub.username, previousPrefs)
      },
    })
  } catch (err) {
    M3eSnackbar.open(
      err instanceof Error ? err.message : 'Unable to unsubscribe',
      { duration: 4000 },
    )
  } finally {
    unsubscribingUid.value = null
  }
}

async function undoUnsubscribe(
  username: string,
  prefs: SubscriptionPreferencesPayload,
): Promise<void> {
  try {
    const restored = await userService.subscribeToUser(username, prefs)
    subscriptions.value = [
      restored,
      ...subscriptions.value.filter((item) => item.user_uid !== restored.user_uid),
    ]
    pushPromptStore.syncHasSubscriptions(subscriptions.value.length > 0)
  } catch {
    // Ignore undo failure
  }
}

function openUserProfile(sub: UserSubscription): void {
  void router.push(getUserProfileRoute(sub.username))
}

function openLiveRace(sub: UserSubscription): void {
  if (!sub.live_race) return
  void router.push(
    getRaceRoute(
      { uid: sub.live_race.uid, slug: sub.live_race.slug, username: sub.username },
      sub.username,
    ),
  )
}

function unsubscribeBtnId(userUid: string): string {
  return `unsubscribe-${userUid}`
}

function formatSubscriptionMeta(sub: UserSubscription): string {
  const parts = [`@${sub.username}`]
  if (sub.live_race) {
    const livePrefix = sub.live_race.session_type === 'practice' ? 'Live practice' : 'Live'
    parts.push(`${livePrefix}: ${sub.live_race.name}`)
  } else if (sub.next_scheduled_race) {
    const scheduled = formatScheduledStart(sub.next_scheduled_race.scheduled_start_at)
    parts.push(
      scheduled
        ? `Next: ${sub.next_scheduled_race.name} · ${scheduled}`
        : `Next: ${sub.next_scheduled_race.name}`,
    )
  }
  return parts.join(' · ')
}

function formatDeviceMeta(device: PushSubscriptionRecord): string {
  const parts: string[] = []
  if (device.endpoint === currentBrowserEndpoint.value) {
    parts.push('This browser')
  }
  const created = formatScheduledStart(device.created_at)
  if (created) {
    parts.push(`Added ${created}`)
  }
  return parts.join(' · ') || 'Registered browser'
}
</script>

<style scoped>
.subscriptions-page {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.section-header {
  margin-top: 0.25rem;
}

.card-section {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.section-subtitle {
  margin: 0.25rem 0 0;
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-medium-font-size);
}

.prefs-list {
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
}

.pref-block {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.pref-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
}

.pref-text {
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
  min-width: 0;
}

.pref-label {
  font-weight: 500;
}

.pref-support {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-small-font-size);
}

.push-browser-panel {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.push-device-status {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  padding: 0.625rem 0.875rem;
  border-radius: var(--md-sys-shape-corner-medium);
  background-color: var(--md-sys-color-surface-container);
}

.push-device-status-text {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  font-size: var(--md-sys-typescale-body-medium-font-size);
}

.push-devices-list {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.push-devices-heading {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-label-medium-font-size);
  font-weight: 500;
}

.compact-list {
  margin-inline: -0.75rem;
}

.subscription-list {
  overflow: visible;
}

.subscription-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  width: 100%;
}

.subscription-row-action {
  min-width: 0;
}

.subscription-row-trailing {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 0.375rem;
  padding-inline-end: 0.5rem;
}

.subscription-scope-chips {
  display: inline-flex;
  align-items: center;
}

@media (max-width: 599.98px) {
  .subscription-row {
    grid-template-columns: minmax(0, 1fr);
    gap: 0.25rem;
    padding-bottom: 0.5rem;
  }

  .subscription-row-trailing {
    justify-content: flex-start;
    padding-inline-start: 1rem;
  }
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
</style>
