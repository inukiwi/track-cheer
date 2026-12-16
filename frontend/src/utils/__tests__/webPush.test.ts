import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import {
  arrayBufferToBase64Url,
  extractPushSubscriptionPayload,
  formatPushDeviceLabel,
  urlBase64ToUint8Array,
} from '../webPush.ts'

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
