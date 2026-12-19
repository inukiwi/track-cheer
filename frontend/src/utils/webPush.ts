export type PushPermissionState = NotificationPermission | 'unsupported'

export const PUSH_PROMPT_DISMISSED_KEY_PREFIX = 'track_cheer_webpush_prompt_dismissed_'

export interface StorageLike {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

export interface PushPromptEligibilityInput {
  authenticated: boolean
  webpushAvailable: boolean
  pushSupported: boolean
  permission: PushPermissionState
  currentBrowserRegistered: boolean
  dismissed: boolean
}

export interface PushBannerEligibilityInput extends PushPromptEligibilityInput {
  notifyWebPush: boolean
  hasSubscriptions: boolean
  promptedAfterSubscribe?: boolean
}

export interface PushSubscriptionPayload {
  endpoint: string
  keys: {
    p256dh: string
    auth: string
  }
}

export interface PushSubscriptionLike {
  endpoint: string
  getKey(name: 'p256dh' | 'auth'): ArrayBuffer | null
}

/**
 * Convert a URL-safe base64 VAPID public key string into a Uint8Array for PushManager.subscribe.
 */
export function urlBase64ToUint8Array(base64String: string): Uint8Array<ArrayBuffer> {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4)
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/')
  const rawData = atob(base64)
  const outputBuffer = new ArrayBuffer(rawData.length)
  const outputArray = new Uint8Array(outputBuffer)
  for (let i = 0; i < rawData.length; i += 1) {
    outputArray[i] = rawData.charCodeAt(i)
  }
  return outputArray
}

/**
 * Encode an ArrayBuffer key from PushSubscription.getKey() as unpadded URL-safe base64.
 */
export function arrayBufferToBase64Url(buffer: ArrayBuffer | null): string {
  if (!buffer) return ''
  const bytes = new Uint8Array(buffer)
  let binary = ''
  for (let i = 0; i < bytes.byteLength; i += 1) {
    binary += String.fromCharCode(bytes[i]!)
  }
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '')
}

/**
 * Extract endpoint and base64url p256dh/auth keys from a browser PushSubscription.
 */
export function extractPushSubscriptionPayload(
  subscription: PushSubscriptionLike | null | undefined,
): PushSubscriptionPayload | null {
  if (!subscription || !subscription.endpoint) return null
  const p256dh = arrayBufferToBase64Url(subscription.getKey('p256dh'))
  const auth = arrayBufferToBase64Url(subscription.getKey('auth'))
  if (!p256dh || !auth) return null
  return {
    endpoint: subscription.endpoint,
    keys: { p256dh, auth },
  }
}

/**
 * Format a stored User-Agent string into a concise human-readable device label.
 */
export function formatPushDeviceLabel(userAgent: string | null | undefined): string {
  if (!userAgent || !userAgent.trim()) {
    return 'Browser device'
  }
  const ua = userAgent

  let browser = 'Browser'
  if (/Edg\//i.test(ua)) {
    browser = 'Edge'
  } else if (/Firefox\//i.test(ua)) {
    browser = 'Firefox'
  } else if (/OPR\//i.test(ua) || /Opera/i.test(ua)) {
    browser = 'Opera'
  } else if (/Chrome\//i.test(ua) || /Chromium\//i.test(ua)) {
    browser = 'Chrome'
  } else if (/Safari\//i.test(ua)) {
    browser = 'Safari'
  }

  let os = ''
  if (/Android/i.test(ua)) {
    os = 'Android'
  } else if (/iPhone|iPad|iPod/i.test(ua)) {
    os = 'iOS'
  } else if (/Windows/i.test(ua)) {
    os = 'Windows'
  } else if (/Mac OS X|Macintosh/i.test(ua)) {
    os = 'macOS'
  } else if (/Linux/i.test(ua)) {
    os = 'Linux'
  }

  return os ? `${browser} on ${os}` : browser
}

export function isWebPushSupported(): boolean {
  return (
    typeof window !== 'undefined' &&
    'serviceWorker' in navigator &&
    'PushManager' in window &&
    'Notification' in window
  )
}

export function getNotificationPermission(): PushPermissionState {
  if (typeof window === 'undefined' || !('Notification' in window)) {
    return 'unsupported'
  }
  return Notification.permission
}

export async function registerServiceWorker(): Promise<ServiceWorkerRegistration | null> {
  if (typeof window === 'undefined' || !('serviceWorker' in navigator) || !window.isSecureContext) {
    return null
  }
  try {
    return await navigator.serviceWorker.register('/sw.js', { scope: '/' })
  } catch {
    return null
  }
}

export async function getCurrentBrowserPushSubscription(): Promise<PushSubscription | null> {
  if (!isWebPushSupported()) return null
  try {
    const registration = await navigator.serviceWorker.getRegistration('/sw.js')
    if (!registration) return null
    return await registration.pushManager.getSubscription()
  } catch {
    return null
  }
}

function keysEqual(a: Uint8Array, b: Uint8Array): boolean {
  if (a.byteLength !== b.byteLength) return false
  for (let i = 0; i < a.byteLength; i += 1) {
    if (a[i] !== b[i]) return false
  }
  return true
}

export async function subscribeBrowserToPush(
  vapidPublicKey: string,
): Promise<PushSubscriptionPayload> {
  if (!isWebPushSupported()) {
    throw new Error('Web Push is not supported in this browser or context (HTTPS required)')
  }

  const permission = await Notification.requestPermission()
  if (permission !== 'granted') {
    throw new Error(
      permission === 'denied'
        ? 'Notification permission was denied in browser settings'
        : 'Notification permission was dismissed',
    )
  }

  await navigator.serviceWorker.register('/sw.js', { scope: '/' })
  const registration = await navigator.serviceWorker.ready

  const applicationServerKey = urlBase64ToUint8Array(vapidPublicKey)
  let subscription = await registration.pushManager.getSubscription()

  if (subscription) {
    const existingKey = subscription.options?.applicationServerKey
    const matchesKey =
      existingKey instanceof ArrayBuffer &&
      keysEqual(new Uint8Array(existingKey), applicationServerKey)
    if (!matchesKey) {
      await subscription.unsubscribe()
      subscription = null
    }
  }

  if (!subscription) {
    subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey,
    })
  }

  const payload = extractPushSubscriptionPayload(subscription)
  if (!payload) {
    throw new Error('Browser failed to provide Web Push encryption keys')
  }
  return payload
}

export async function unsubscribeBrowserFromPush(): Promise<string | null> {
  const subscription = await getCurrentBrowserPushSubscription()
  if (!subscription) return null
  const { endpoint } = subscription
  await subscription.unsubscribe()
  return endpoint
}

export function getPushPromptDismissedKey(userUid: string): string {
  return `${PUSH_PROMPT_DISMISSED_KEY_PREFIX}${userUid}`
}

function resolveDefaultStorage(): StorageLike | null {
  try {
    return typeof globalThis !== 'undefined' && 'localStorage' in globalThis
      ? globalThis.localStorage
      : null
  } catch {
    return null
  }
}

export function isPushPromptDismissed(
  userUid: string | null | undefined,
  storage?: StorageLike | null,
): boolean {
  if (!userUid) return false
  const resolved = storage === undefined ? resolveDefaultStorage() : storage
  if (!resolved) return false
  try {
    return resolved.getItem(getPushPromptDismissedKey(userUid)) === '1'
  } catch {
    return false
  }
}

export function setPushPromptDismissed(
  userUid: string | null | undefined,
  dismissed: boolean,
  storage?: StorageLike | null,
): void {
  if (!userUid) return
  const resolved = storage === undefined ? resolveDefaultStorage() : storage
  if (!resolved) return
  try {
    const key = getPushPromptDismissedKey(userUid)
    if (dismissed) {
      resolved.setItem(key, '1')
    } else {
      resolved.removeItem(key)
    }
  } catch {
    // Ignore storage quota/access errors
  }
}

export function isEndpointRegistered(
  browserEndpoint: string | null | undefined,
  registeredEndpoints: readonly string[],
): boolean {
  return Boolean(browserEndpoint) && registeredEndpoints.includes(browserEndpoint!)
}

export function canPromptToEnablePush(input: PushPromptEligibilityInput): boolean {
  return (
    input.authenticated &&
    input.webpushAvailable &&
    input.pushSupported &&
    input.permission !== 'denied' &&
    !input.currentBrowserRegistered &&
    !input.dismissed
  )
}

export function shouldShowPushPromptBanner(
  input: PushBannerEligibilityInput,
): boolean {
  return (
    canPromptToEnablePush(input) &&
    (Boolean(input.promptedAfterSubscribe) || (input.notifyWebPush && input.hasSubscriptions))
  )
}
