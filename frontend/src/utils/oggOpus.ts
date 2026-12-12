const OGG_CRC_TABLE = new Uint32Array(256)
for (let i = 0; i < 256; i++) {
  let r = i << 24
  for (let j = 0; j < 8; j++) {
    r = (r & 0x80_00_00_00) !== 0 ? ((r << 1) ^ 0x04_c1_1d_b7) : (r << 1)
  }
  OGG_CRC_TABLE[i] = r >>> 0
}

export function computeOggCrc(data: Uint8Array): number {
  let crc = 0
  for (const datum of data) {
    crc = ((crc << 8) ^ OGG_CRC_TABLE[((crc >>> 24) ^ datum) & 0xff]!) >>> 0
  }
  return crc
}

export function createOggPage(
  headerType: number,
  granulePos: bigint,
  serial: number,
  seq: number,
  segments: number[],
  payload: Uint8Array,
): Uint8Array {
  const pageLen = 27 + segments.length + payload.length
  const page = new Uint8Array(pageLen)
  const view = new DataView(page.buffer)

  page[0] = 0x4f // 'O'
  page[1] = 0x67 // 'g'
  page[2] = 0x67 // 'g'
  page[3] = 0x53 // 'S'
  page[4] = 0
  page[5] = headerType
  view.setBigUint64(6, granulePos, true)
  view.setUint32(14, serial >>> 0, true)
  view.setUint32(18, seq >>> 0, true)
  view.setUint32(22, 0, true)
  page[26] = segments.length
  page.set(segments, 27)
  page.set(payload, 27 + segments.length)

  const crc = computeOggCrc(page)
  view.setUint32(22, crc, true)

  return page
}

function readEbmlId(buffer: Uint8Array, offset: number): { id: number; length: number } | null {
  if (offset >= buffer.length) return null
  const b0 = buffer[offset]!
  let length = 0
  let mask = 0x80

  for (let i = 1; i <= 4; i++) {
    if ((b0 & mask) !== 0) {
      length = i
      break
    }
    mask >>= 1
  }
  if (length === 0 || offset + length > buffer.length) {
    return null
  }

  let id = 0
  for (let i = 0; i < length; i++) {
    id = id * 256 + buffer[offset + i]!
  }
  return { id: id >>> 0, length }
}

function readEbmlSize(buffer: Uint8Array, offset: number): { size: number; length: number } | null {
  if (offset >= buffer.length) return null
  const b0 = buffer[offset]!
  let length = 0
  let mask = 0x80

  for (let i = 1; i <= 8; i++) {
    if ((b0 & mask) !== 0) {
      length = i
      break
    }
    mask >>= 1
  }
  if (length === 0 || offset + length > buffer.length) {
    return null
  }

  let size = b0 & (mask - 1)
  let allOnes = (b0 & (mask - 1)) === mask - 1
  for (let i = 1; i < length; i++) {
    const b = buffer[offset + i]!
    size = size * 256 + b
    if (b !== 0xff) {
      allOnes = false
    }
  }
  if (allOnes) {
    return { size: -1, length }
  }
  return { size, length }
}

export function extractOpusPacketsFromWebM(webmBytes: Uint8Array): Uint8Array[] {
  const packets: Uint8Array[] = []
  let offset = 0

  while (offset < webmBytes.length) {
    const idInfo = readEbmlId(webmBytes, offset)
    if (!idInfo) break

    const sizeInfo = readEbmlSize(webmBytes, offset + idInfo.length)
    if (!sizeInfo) break

    const dataOffset = offset + idInfo.length + sizeInfo.length
    const elementId = idInfo.id
    const elementSize = sizeInfo.size

    // Descend into Segment (0x18538067), Cluster (0x1f43b675), BlockGroup (0xa0)
    if (elementId === 0x18_53_80_67 || elementId === 0x1f_43_b6_75 || elementId === 0xa0) {
      offset = dataOffset
      continue
    }

    // SimpleBlock (0xa3) or Block (0xa1)
    if (
      (elementId === 0xa3 || elementId === 0xa1) &&
      elementSize > 3 &&
      dataOffset + elementSize <= webmBytes.length
    ) {
      const trackVint = readEbmlSize(webmBytes, dataOffset)
      if (trackVint) {
        const flagsOffset = dataOffset + trackVint.length + 2
        if (flagsOffset < dataOffset + elementSize) {
          const opusDataOffset = flagsOffset + 1
          const opusDataLen = dataOffset + elementSize - opusDataOffset
          if (opusDataLen > 0) {
            packets.push(webmBytes.slice(opusDataOffset, opusDataOffset + opusDataLen))
          }
        }
      }
    }

    offset = elementSize >= 0 ? dataOffset + elementSize : dataOffset
  }

  return packets
}

function concatUint8Arrays(arrays: Uint8Array[]): Uint8Array<ArrayBuffer> {
  const totalLen = arrays.reduce((acc, arr) => acc + arr.length, 0)
  const result = new Uint8Array(new ArrayBuffer(totalLen))
  let offset = 0
  for (const arr of arrays) {
    result.set(arr, offset)
    offset += arr.length
  }
  return result
}

export function muxOpusPacketsToOgg(
  packets: Uint8Array[],
  durationSeconds: number,
  inputSampleRate = 24_000,
): Blob {
  const serial = Math.floor(Math.random() * 0x7f_ff_ff_ff) | 0x10_00_00_00
  const pages: Uint8Array[] = []
  let seq = 0

  // OpusHead (RFC 7845 Section 5.1)
  const headPayload = new Uint8Array(19)
  headPayload.set([0x4f, 0x70, 0x75, 0x73, 0x48, 0x65, 0x61, 0x64], 0) // "OpusHead"
  headPayload[8] = 1 // Version
  headPayload[9] = 1 // Mono channel
  const headView = new DataView(headPayload.buffer)
  headView.setUint16(10, 0, true) // Pre-skip
  headView.setUint32(12, Math.round(inputSampleRate), true) // Input sample rate
  headView.setInt16(16, 0, true) // Output gain
  headPayload[18] = 0 // Channel mapping family

  pages.push(createOggPage(0x02, 0n, serial, seq++, [19], headPayload))

  // OpusTags (RFC 7845 Section 5.2)
  const vendor = new TextEncoder().encode('track-cheer')
  const tagsPayload = new Uint8Array(8 + 4 + vendor.length + 4)
  tagsPayload.set([0x4f, 0x70, 0x75, 0x73, 0x54, 0x61, 0x67, 0x73], 0) // "OpusTags"
  const tagsView = new DataView(tagsPayload.buffer)
  tagsView.setUint32(8, vendor.length, true)
  tagsPayload.set(vendor, 12)
  tagsView.setUint32(12 + vendor.length, 0, true)

  pages.push(createOggPage(0x00, 0n, serial, seq++, [tagsPayload.length], tagsPayload))

  let currentSegments: number[] = []
  let currentPayloadChunks: Uint8Array[] = []
  const validPackets = packets.filter((pkt) => pkt.length > 0)
  const totalPackets = validPackets.length

  for (let i = 0; i < totalPackets; i++) {
    const pkt = validPackets[i]!
    let remaining = pkt.length
    const pktSegments: number[] = []
    while (remaining >= 255) {
      pktSegments.push(255)
      remaining -= 255
    }
    pktSegments.push(remaining)

    if (currentSegments.length + pktSegments.length > 250 && currentSegments.length > 0) {
      const pagePayload = concatUint8Arrays(currentPayloadChunks)
      const fraction = (i + 1) / totalPackets
      const currentGranule = BigInt(Math.max(1, Math.round(fraction * durationSeconds * 48_000)))
      pages.push(createOggPage(0x00, currentGranule, serial, seq++, currentSegments, pagePayload))

      currentSegments = []
      currentPayloadChunks = []
    }

    currentSegments.push(...pktSegments)
    currentPayloadChunks.push(pkt)
  }

  if (currentSegments.length > 0) {
    const finalPayload = concatUint8Arrays(currentPayloadChunks)
    const finalGranule = BigInt(Math.max(1, Math.round(durationSeconds * 48_000)))
    pages.push(createOggPage(0x04, finalGranule, serial, seq++, currentSegments, finalPayload))
  }

  const combinedBytes = concatUint8Arrays(pages)
  return new Blob([combinedBytes], { type: 'audio/ogg' })
}

export async function ensureOggOpus(
  blob: Blob,
  durationSeconds: number,
  inputSampleRate = 24_000,
): Promise<Blob> {
  const arrayBuffer = await blob.arrayBuffer()
  const bytes = new Uint8Array(arrayBuffer)

  // Already an Ogg stream ('OggS')
  if (
    bytes.length >= 4 &&
    bytes[0] === 0x4f &&
    bytes[1] === 0x67 &&
    bytes[2] === 0x67 &&
    bytes[3] === 0x53
  ) {
    if (blob.type === 'audio/ogg') {
      return blob
    }
    const copy = new Uint8Array(new ArrayBuffer(bytes.byteLength))
    copy.set(bytes)
    return new Blob([copy], { type: 'audio/ogg' })
  }

  const packets = extractOpusPacketsFromWebM(bytes)
  if (packets.length === 0) {
    throw new Error(
      'Unsupported audio recording format. Please try Chrome, Firefox, or send a text cheer instead.',
    )
  }

  return muxOpusPacketsToOgg(packets, durationSeconds, inputSampleRate)
}
