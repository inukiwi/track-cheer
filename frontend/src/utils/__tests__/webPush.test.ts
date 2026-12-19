import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import {
  PUSH_PROMPT_DISMISSED_KEY_PREFIX,
  arrayBufferToBase64Url,
  canPromptToEnablePush,
  extractPushSubscriptionPayload,
  formatPushDeviceLabel,
  getPushPromptDismissedKey,
  isEndpointRegistered,
  isPushPromptDismissed,
  setPushPromptDismissed,
  shouldShowPushPromptBanner,
  urlBase64ToUint8Array,
} from '../webPush.ts'
import type { StorageLike } from '../webPush.ts'

describe('webPush base64url helpers', () => {
  it('decodes unpadded URL-safe base64 VAPID keys to Uint8Array', () => {
    // 3 bytes [0xfb, 0xff, 0xbf] -> standard base64 "+/+/" -> base64url "-_-_"
    const decoded = urlBase64ToUint8Array('-_-_')
    assert.deepEqual(Array.from(decoded), [0xfb, 0xff, 0xbf])
  })

  it('encodes ArrayBuffer keys to unpadded URL-safe base64', () => {
    const bytes = new Uint8Array([0xfb, 0xff, 0xbf, 0x01])
    assert.equal(arrayBufferToBase64Url(bytes.buffer), '-_-_AQ')
    assert.equal(arrayBufferToBase64Url(null), '')
  })

  it('extracts endpoint and keys from a PushSubscription-like object', () => {
    const p256dh = new Uint8Array([1, 2, 3, 4]).buffer
    const auth = new Uint8Array([5, 6, 7, 8]).buffer
    const payload = extractPushSubscriptionPayload({
      endpoint: 'https://push.example.com/sub/123',
      getKey(name) {
        return name === 'p256dh' ? p256dh : auth
      },
    })
    assert.deepEqual(payload, {
      endpoint: 'https://push.example.com/sub/123',
      keys: {
        p256dh: 'AQIDBA',
        auth: 'BQYHCA',
      },
    })

    assert.equal(
      extractPushSubscriptionPayload({
        endpoint: 'https://push.example.com/sub/123',
        getKey: () => null,
      }),
      null,
    )
    assert.equal(extractPushSubscriptionPayload(null), null)
  })
})

describe('formatPushDeviceLabel', () => {
  it('formats common browser and OS combinations', () => {
    assert.equal(
      formatPushDeviceLabel(
        'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
      ),
      'Chrome on Linux',
    )
    assert.equal(
      formatPushDeviceLabel(
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:122.0) Gecko/20100101 Firefox/122.0',
      ),
      'Firefox on macOS',
    )
    assert.equal(
      formatPushDeviceLabel(
        'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Version/17.0 Mobile/15E148 Safari/604.1',
      ),
      'Safari on iOS',
    )
    assert.equal(formatPushDeviceLabel(null), 'Browser device')
    assert.equal(formatPushDeviceLabel('   '), 'Browser device')
  })
})

function createMemoryStorage(): StorageLike {
  const map = new Map<string, string>()
  return {
    getItem: (key) => map.get(key) ?? null,
    setItem: (key, value) => {
      map.set(key, value)
    },
    removeItem: (key) => {
      map.delete(key)
    },
  }
}

describe('webPush prompt helpers', () => {
  it('tracks dismissal per user in storage', () => {
    const storage = createMemoryStorage()
    assert.equal(
      getPushPromptDismissedKey('user-1'),
      `${PUSH_PROMPT_DISMISSED_KEY_PREFIX}user-1`,
    )
    assert.equal(isPushPromptDismissed('user-1', storage), false)

    setPushPromptDismissed('user-1', true, storage)
    assert.equal(isPushPromptDismissed('user-1', storage), true)
    assert.equal(isPushPromptDismissed('user-2', storage), false)

    setPushPromptDismissed('user-1', false, storage)
    assert.equal(isPushPromptDismissed('user-1', storage), false)

    assert.equal(isPushPromptDismissed(null, storage), false)
    assert.equal(isPushPromptDismissed('', storage), false)
    assert.equal(isPushPromptDismissed('user-1', null), false)
    setPushPromptDismissed(null, true, storage)
    setPushPromptDismissed('user-1', true, null)
    assert.equal(isPushPromptDismissed('user-1', storage), false)
  })

  it('checks whether the browser endpoint is registered', () => {
    const endpoints = ['https://push.example.com/1', 'https://push.example.com/2']
    assert.equal(isEndpointRegistered('https://push.example.com/1', endpoints), true)
    assert.equal(isEndpointRegistered('https://push.example.com/3', endpoints), false)
    assert.equal(isEndpointRegistered(null, endpoints), false)
    assert.equal(isEndpointRegistered(undefined, endpoints), false)
    assert.equal(isEndpointRegistered('', endpoints), false)
  })

  it('evaluates canPromptToEnablePush eligibility', () => {
    const base = {
      authenticated: true,
      webpushAvailable: true,
      pushSupported: true,
      permission: 'default' as const,
      currentBrowserRegistered: false,
      dismissed: false,
    }

    assert.equal(canPromptToEnablePush(base), true)
    assert.equal(canPromptToEnablePush({ ...base, permission: 'granted' }), true)
    assert.equal(canPromptToEnablePush({ ...base, authenticated: false }), false)
    assert.equal(canPromptToEnablePush({ ...base, webpushAvailable: false }), false)
    assert.equal(canPromptToEnablePush({ ...base, pushSupported: false }), false)
    assert.equal(canPromptToEnablePush({ ...base, permission: 'denied' }), false)
    assert.equal(canPromptToEnablePush({ ...base, permission: 'unsupported' }), true)
    assert.equal(canPromptToEnablePush({ ...base, currentBrowserRegistered: true }), false)
    assert.equal(canPromptToEnablePush({ ...base, dismissed: true }), false)
  })

  it('evaluates shouldShowPushPromptBanner eligibility', () => {
    const base = {
      authenticated: true,
      webpushAvailable: true,
      pushSupported: true,
      permission: 'default' as const,
      currentBrowserRegistered: false,
      dismissed: false,
      notifyWebPush: true,
      hasSubscriptions: true,
      promptedAfterSubscribe: false,
    }

    assert.equal(shouldShowPushPromptBanner(base), true)
    assert.equal(shouldShowPushPromptBanner({ ...base, notifyWebPush: false }), false)
    assert.equal(shouldShowPushPromptBanner({ ...base, hasSubscriptions: false }), false)
    assert.equal(
      shouldShowPushPromptBanner({
        ...base,
        notifyWebPush: false,
        hasSubscriptions: false,
        promptedAfterSubscribe: true,
      }),
      true,
    )
    assert.equal(
      shouldShowPushPromptBanner({
        ...base,
        promptedAfterSubscribe: true,
        dismissed: true,
      }),
      false,
    )
    assert.equal(
      shouldShowPushPromptBanner({
        ...base,
        promptedAfterSubscribe: true,
        permission: 'denied',
      }),
      false,
    )
    assert.equal(
      shouldShowPushPromptBanner({
        ...base,
        promptedAfterSubscribe: true,
        currentBrowserRegistered: true,
      }),
      false,
    )
  })
})
