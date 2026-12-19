import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { userService } from '@/services/user'
import { useAuthStore } from '@/stores/auth'
import { useConfigStore } from '@/stores/config'
import type { PushPermissionState } from '@/utils/webPush'
import {
  canPromptToEnablePush,
  getCurrentBrowserPushSubscription,
  getNotificationPermission,
  isEndpointRegistered,
  isPushPromptDismissed,
  isWebPushSupported,
  setPushPromptDismissed,
  shouldShowPushPromptBanner,
  subscribeBrowserToPush,
} from '@/utils/webPush'

export interface PostSubscribePromptTarget {
  displayName: string
  scope: 'races' | 'practice'
}

export interface SubscriptionsViewSyncPayload {
  notifyWebPush: boolean
  hasSubscriptions: boolean
  registeredEndpoints: string[]
  currentBrowserEndpoint: string | null
}

export const usePushPromptStore = defineStore('pushPrompt', () => {
  const authStore = useAuthStore()
  const configStore = useConfigStore()

  const loadedForUserUid = ref<string | null>(null)
  const loading = ref(false)
  const enabling = ref(false)
  const notifyWebPush = ref(false)
  const hasSubscriptions = ref(false)
  const currentBrowserEndpoint = ref<string | null>(null)
  const registeredEndpoints = ref<string[]>([])
  const permission = ref<PushPermissionState>(getNotificationPermission())
  const dismissed = ref(false)
  const postSubscribeTarget = ref<PostSubscribePromptTarget | null>(null)

  let refreshPromise: Promise<void> | null = null
  let refreshUserUid: string | null = null

  const pushSupported = computed(() => isWebPushSupported())
  const webpushAvailable = computed(
    () => configStore.webpushEnabled === true && Boolean(configStore.vapidPublicKey),
  )
  const currentBrowserRegistered = computed(
    () =>
      permission.value === 'granted' &&
      isEndpointRegistered(currentBrowserEndpoint.value, registeredEndpoints.value),
  )
  const canPrompt = computed(() =>
    canPromptToEnablePush({
      authenticated: authStore.isAuthenticated,
      webpushAvailable: webpushAvailable.value,
      pushSupported: pushSupported.value,
      permission: permission.value,
      currentBrowserRegistered: currentBrowserRegistered.value,
      dismissed: dismissed.value,
    }),
  )
  const showBanner = computed(
    () =>
      loadedForUserUid.value !== null &&
      loadedForUserUid.value === authStore.user?.uid &&
      shouldShowPushPromptBanner({
        authenticated: authStore.isAuthenticated,
        webpushAvailable: webpushAvailable.value,
        pushSupported: pushSupported.value,
        permission: permission.value,
        currentBrowserRegistered: currentBrowserRegistered.value,
        dismissed: dismissed.value,
        notifyWebPush: notifyWebPush.value,
        hasSubscriptions: hasSubscriptions.value,
        promptedAfterSubscribe: postSubscribeTarget.value !== null,
      }),
  )

  function reset(): void {
    loadedForUserUid.value = null
    loading.value = false
    enabling.value = false
    notifyWebPush.value = false
    hasSubscriptions.value = false
    currentBrowserEndpoint.value = null
    registeredEndpoints.value = []
    permission.value = getNotificationPermission()
    dismissed.value = false
    postSubscribeTarget.value = null
    refreshPromise = null
    refreshUserUid = null
  }

  async function refresh(force = false): Promise<void> {
    if (!authStore.isAuthenticated || !authStore.user) {
      reset()
      return
    }

    const userUid = authStore.user.uid
    permission.value = getNotificationPermission()
    dismissed.value = isPushPromptDismissed(userUid)

    if (!force && loadedForUserUid.value === userUid) return
    if (!force && refreshPromise && refreshUserUid === userUid) {
      return refreshPromise
    }

    const task = (async () => {
      loading.value = true
      try {
        await configStore.loadConfig()
        if (authStore.user?.uid !== userUid) return

        if (
          !webpushAvailable.value ||
          !isWebPushSupported() ||
          permission.value === 'denied' ||
          dismissed.value
        ) {
          loadedForUserUid.value = userUid
          return
        }

        const [prefs, subs, devices, browserSub] = await Promise.all([
          userService.getNotificationPreferences(),
          userService.listSubscriptions(),
          userService.listPushSubscriptions(),
          getCurrentBrowserPushSubscription(),
        ])
        if (authStore.user?.uid !== userUid) return

        notifyWebPush.value = prefs.notify_web_push
        hasSubscriptions.value = subs.length > 0
        registeredEndpoints.value = devices.map((device) => device.endpoint)
        currentBrowserEndpoint.value = browserSub?.endpoint ?? null
        permission.value = getNotificationPermission()
        dismissed.value = isPushPromptDismissed(userUid)
        loadedForUserUid.value = userUid
      } catch {
        // Leave loadedForUserUid unset so we don't falsely show the banner
      } finally {
        if (refreshUserUid === userUid) {
          loading.value = false
          refreshPromise = null
          refreshUserUid = null
        }
      }
    })()

    refreshUserUid = userUid
    refreshPromise = task
    return task
  }

  async function promptAfterSubscribe(
    displayName: string,
    scope: 'races' | 'practice',
  ): Promise<void> {
    if (!authStore.isAuthenticated || !authStore.user) return

    const userUid = authStore.user.uid
    hasSubscriptions.value = true
    permission.value = getNotificationPermission()
    dismissed.value = isPushPromptDismissed(userUid)

    if (dismissed.value || permission.value === 'denied' || !isWebPushSupported()) return

    if (loadedForUserUid.value !== userUid || !webpushAvailable.value) {
      await refresh(true)
    } else {
      const browserSub = await getCurrentBrowserPushSubscription()
      currentBrowserEndpoint.value = browserSub?.endpoint ?? null
      permission.value = getNotificationPermission()
    }

    if (authStore.user?.uid === userUid && canPrompt.value) {
      postSubscribeTarget.value = { displayName, scope }
    }
  }

  function dismissPrompt(): void {
    postSubscribeTarget.value = null
    if (authStore.user?.uid) {
      setPushPromptDismissed(authStore.user.uid, true)
      dismissed.value = true
    }
  }

  async function enableOnCurrentBrowser(): Promise<void> {
    if (enabling.value) return
    // Read VAPID key and trigger requestPermission before any await to preserve user gesture activation
    const vapidKey = configStore.vapidPublicKey
    if (!vapidKey) {
      throw new Error('Server Web Push key is not configured')
    }

    enabling.value = true
    try {
      const payload = await subscribeBrowserToPush(vapidKey)
      permission.value = getNotificationPermission()
      const saved = await userService.registerPushSubscription({
        ...payload,
        user_agent: navigator.userAgent,
      })
      currentBrowserEndpoint.value = saved.endpoint
      if (!registeredEndpoints.value.includes(saved.endpoint)) {
        registeredEndpoints.value = [saved.endpoint, ...registeredEndpoints.value]
      }
      if (!notifyWebPush.value) {
        const updated = await userService.updateNotificationPreferences({
          notify_web_push: true,
        })
        notifyWebPush.value = updated.notify_web_push
      }
      if (authStore.user?.uid) {
        setPushPromptDismissed(authStore.user.uid, false)
        dismissed.value = false
        loadedForUserUid.value = authStore.user.uid
      }
      postSubscribeTarget.value = null
    } catch (err) {
      permission.value = getNotificationPermission()
      if (permission.value === 'denied') {
        postSubscribeTarget.value = null
      }
      throw err
    } finally {
      enabling.value = false
    }
  }

  function syncFromSubscriptionsView(payload: SubscriptionsViewSyncPayload): void {
    notifyWebPush.value = payload.notifyWebPush
    hasSubscriptions.value = payload.hasSubscriptions
    registeredEndpoints.value = payload.registeredEndpoints
    currentBrowserEndpoint.value = payload.currentBrowserEndpoint
    permission.value = getNotificationPermission()
    dismissed.value = isPushPromptDismissed(authStore.user?.uid)
    loadedForUserUid.value = authStore.user?.uid ?? null
  }

  function markEnabledFromSettings(endpoint: string, notifyWebPushEnabled: boolean): void {
    if (authStore.user?.uid) {
      setPushPromptDismissed(authStore.user.uid, false)
      loadedForUserUid.value = authStore.user.uid
    }
    dismissed.value = false
    permission.value = getNotificationPermission()
    currentBrowserEndpoint.value = endpoint
    if (!registeredEndpoints.value.includes(endpoint)) {
      registeredEndpoints.value = [endpoint, ...registeredEndpoints.value]
    }
    notifyWebPush.value = notifyWebPushEnabled
    postSubscribeTarget.value = null
  }

  function markDisabledOnCurrentBrowser(removedEndpoint?: string | null): void {
    if (removedEndpoint) {
      registeredEndpoints.value = registeredEndpoints.value.filter(
        (endpoint) => endpoint !== removedEndpoint,
      )
    }
    currentBrowserEndpoint.value = null
    if (authStore.user?.uid) {
      setPushPromptDismissed(authStore.user.uid, true)
    }
    dismissed.value = true
    postSubscribeTarget.value = null
  }

  function syncRegisteredEndpoints(endpoints: string[]): void {
    registeredEndpoints.value = endpoints
  }

  function syncNotifyWebPush(enabled: boolean): void {
    notifyWebPush.value = enabled
  }

  function syncHasSubscriptions(has: boolean): void {
    hasSubscriptions.value = has
  }

  return {
    loadedForUserUid,
    loading,
    enabling,
    notifyWebPush,
    hasSubscriptions,
    currentBrowserEndpoint,
    registeredEndpoints,
    permission,
    dismissed,
    postSubscribeTarget,
    pushSupported,
    webpushAvailable,
    currentBrowserRegistered,
    canPrompt,
    showBanner,
    reset,
    refresh,
    promptAfterSubscribe,
    dismissPrompt,
    enableOnCurrentBrowser,
    syncFromSubscriptionsView,
    markEnabledFromSettings,
    markDisabledOnCurrentBrowser,
    syncRegisteredEndpoints,
    syncNotifyWebPush,
    syncHasSubscriptions,
  }
})
