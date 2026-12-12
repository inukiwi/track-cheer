import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import {
  computeOggCrc,
  createOggPage,
  ensureOggOpus,
  extractOpusPacketsFromWebM,
  muxOpusPacketsToOgg,
} from '../oggOpus.ts'

function concatBytes(...chunks: Uint8Array[]): Uint8Array {
  const total = chunks.reduce((sum, c) => sum + c.length, 0)
  const out = new Uint8Array(total)
  let offset = 0
  for (const chunk of chunks) {
    out.set(chunk, offset)
    offset += chunk.length
  }
  return out
}

function buildSyntheticWebM(opusPayloads: Uint8Array[]): Uint8Array {
  const blocks = opusPayloads.map((payload) => {
    // Track VINT = 0x81 (track 1), 2-byte relative timecode, 1-byte flags = 0x80
    const blockBody = concatBytes(new Uint8Array([0x81, 0x00, 0x00, 0x80]), payload)
    // SimpleBlock ID = 0xa3, 1-byte EBML size VINT (0x80 | len)
    return concatBytes(new Uint8Array([0xa3, 0x80 | blockBody.length]), blockBody)
  })
  const clusterBody = concatBytes(...blocks)
  const cluster = concatBytes(new Uint8Array([0x1f, 0x43, 0xb6, 0x75, 0x80 | clusterBody.length]), clusterBody)
  const segment = concatBytes(new Uint8Array([0x18, 0x53, 0x80, 0x67, 0x80 | cluster.length]), cluster)
  return segment
}

describe('computeOggCrc & createOggPage', () => {
  it('computes deterministic CRC-32 and writes valid OggS header fields', () => {
    const payload = new Uint8Array([1, 2, 3, 4])
    const page = createOggPage(0x02, 48_000n, 0x12345678, 0, [payload.length], payload)

    assert.equal(String.fromCharCode(...page.slice(0, 4)), 'OggS')
    assert.equal(page[5], 0x02)

    const view = new DataView(page.buffer)
    assert.equal(view.getBigUint64(6, true), 48_000n)
    assert.equal(view.getUint32(14, true), 0x12345678)
    assert.equal(view.getUint32(18, true), 0)

    const storedCrc = view.getUint32(22, true)
    assert.notEqual(storedCrc, 0)

    const zeroed = page.slice()
    new DataView(zeroed.buffer).setUint32(22, 0, true)
    assert.equal(computeOggCrc(zeroed), storedCrc)
  })
})

describe('extractOpusPacketsFromWebM', () => {
  it('extracts Opus payloads from synthetic WebM SimpleBlocks', () => {
    const p1 = new Uint8Array([0xf8, 0xff, 0xfe, 0x01])
    const p2 = new Uint8Array([0xf8, 0xaa, 0xbb])
    const webm = buildSyntheticWebM([p1, p2])

    const extracted = extractOpusPacketsFromWebM(webm)
    assert.equal(extracted.length, 2)
    assert.deepEqual(extracted[0], p1)
    assert.deepEqual(extracted[1], p2)
  })
})

describe('muxOpusPacketsToOgg & ensureOggOpus', () => {
  it('muxes Opus packets into a 3-page Ogg/Opus blob with OpusHead, OpusTags, and EOS', async () => {
    const packet = new Uint8Array([0xf8, 0xff, 0xfe])
    const oggBlob = muxOpusPacketsToOgg([packet], 1.5, 48_000)
    assert.equal(oggBlob.type, 'audio/ogg')

    const bytes = new Uint8Array(await oggBlob.arrayBuffer())
    assert.equal(String.fromCharCode(...bytes.slice(0, 4)), 'OggS')
    assert.equal(bytes[5], 0x02) // BOS

    // OpusHead payload begins at offset 28 (27 + 1 segment)
    assert.equal(String.fromCharCode(...bytes.slice(28, 36)), 'OpusHead')
    assert.equal(new DataView(bytes.buffer).getUint32(40, true), 48_000)

    // Verify all 3 OggS pages exist and last page carries EOS (0x04)
    const pageOffsets: number[] = []
    for (let i = 0; i <= bytes.length - 4; i++) {
      if (bytes[i] === 0x4f && bytes[i + 1] === 0x67 && bytes[i + 2] === 0x67 && bytes[i + 3] === 0x53) {
        pageOffsets.push(i)
      }
    }
    assert.equal(pageOffsets.length, 3)
    const lastOffset = pageOffsets[2]!
    assert.equal(bytes[lastOffset + 5], 0x04)
    assert.equal(new DataView(bytes.buffer).getBigUint64(lastOffset + 6, true), 72_000n)
  })

  it('passes through existing OggS streams, remuxes WebM, and rejects invalid bytes', async () => {
    const packet = new Uint8Array([0xf8, 0xff, 0xfe])
    const existingOgg = muxOpusPacketsToOgg([packet], 1.0)
    const passthrough = await ensureOggOpus(existingOgg, 1.0)
    assert.equal(passthrough, existingOgg)

    const webmBytes = buildSyntheticWebM([packet])
    const webmBlob = new Blob([new Uint8Array(webmBytes)], { type: 'audio/webm' })
    const remuxed = await ensureOggOpus(webmBlob, 1.0, 24_000)
    assert.equal(remuxed.type, 'audio/ogg')
    const remuxedBytes = new Uint8Array(await remuxed.arrayBuffer())
    assert.equal(String.fromCharCode(...remuxedBytes.slice(0, 4)), 'OggS')

    const invalidBlob = new Blob([new Uint8Array([0x00, 0x01, 0x02, 0x03])], {
      type: 'application/octet-stream',
    })
    await assert.rejects(() => ensureOggOpus(invalidBlob, 1.0), /Unsupported audio recording format/)
  })
})
