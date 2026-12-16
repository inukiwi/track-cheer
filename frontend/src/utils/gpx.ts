import type { GpxRoutePreview, RouteCoordinate } from '../types/race'

export const MAX_GPX_FILE_SIZE_BYTES = 10 * 1024 * 1024
export const MAX_GPX_POINTS = 100_000

const HEADER_SCAN_LENGTH = 4096

function haversineKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180
  const earthRadiusKm = 6371
  const dLat = toRad(lat2 - lat1)
  const dLon = toRad(lon2 - lon1)
  const rLat1 = toRad(lat1)
  const rLat2 = toRad(lat2)

  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.sin(dLon / 2) * Math.sin(dLon / 2) * Math.cos(rLat1) * Math.cos(rLat2)

  return earthRadiusKm * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a))
}

function computeDistanceKm(route: RouteCoordinate[]): number | null {
  if (route.length < 2) return null
  let totalKm = 0
  for (let i = 0; i < route.length - 1; i++) {
    const p1 = route[i]!
    const p2 = route[i + 1]!
    totalKm += haversineKm(p1.latitude, p1.longitude, p2.latitude, p2.longitude)
  }
  return Math.round(totalKm * 10) / 10
}

/**
 * Returns true when the filename has a case-insensitive `.gpx` extension.
 */
export function isGpxFilename(filename: string | null | undefined): boolean {
  return Boolean(filename && filename.toLowerCase().endsWith('.gpx'))
}

/**
 * Validates file extension and byte size against backend upload limits.
 */
export function validateGpxFile(
  file: { name: string; size: number },
  maxSizeBytes = MAX_GPX_FILE_SIZE_BYTES,
): string | null {
  if (!isGpxFilename(file.name)) {
    return 'Invalid file format: please select a .gpx file'
  }
  if (file.size <= 0) {
    return 'The selected GPX file is empty'
  }
  if (file.size > maxSizeBytes) {
    const label =
      maxSizeBytes >= 1024 * 1024 && maxSizeBytes % (1024 * 1024) === 0
        ? `${maxSizeBytes / (1024 * 1024)} MB`
        : formatFileSize(maxSizeBytes)
    return `GPX file exceeds the ${label} size limit`
  }
  return null
}

function parseCoordinate(raw: string | null, min: number, max: number, label: string): number {
  if (raw === null || raw.trim() === '') {
    throw new Error(`Invalid GPX track point: missing ${label}`)
  }
  const value = Number(raw)
  if (!Number.isFinite(value) || value < min || value > max) {
    throw new Error(`Invalid GPX track point: ${label} out of range`)
  }
  return value
}

function extractTrackPointsWithDomParser(xmlText: string, maxPoints: number): RouteCoordinate[] {
  const doc = new DOMParser().parseFromString(xmlText, 'application/xml')
  if (doc.getElementsByTagName('parsererror').length > 0) {
    throw new Error('Failed to parse GPX file')
  }

  const nsPoints = doc.getElementsByTagNameNS('*', 'trkpt')
  const elements = nsPoints.length > 0 ? nsPoints : doc.getElementsByTagName('trkpt')

  const route: RouteCoordinate[] = []
  for (let i = 0; i < elements.length; i++) {
    const el = elements[i]!
    const latitude = parseCoordinate(el.getAttribute('lat'), -90, 90, 'latitude')
    const longitude = parseCoordinate(el.getAttribute('lon'), -180, 180, 'longitude')
    route.push({ latitude, longitude })
    if (route.length > maxPoints) {
      throw new Error(`GPX file exceeds the maximum allowed ${maxPoints.toLocaleString()} track points`)
    }
  }
  return route
}

function extractAttr(attrs: string, name: string): string | null {
  const match = new RegExp(`(?:^|\\s)${name}\\s*=\\s*(?:"([^"]*)"|'([^']*)')`, 'i').exec(attrs)
  return match ? (match[1] ?? match[2] ?? null) : null
}

function extractTrackPointsFallback(xmlText: string, maxPoints: number): RouteCoordinate[] {
  if (!/<(?:\w+:)?gpx\b/i.test(xmlText) || !/<\/(?:\w+:)?gpx\s*>/i.test(xmlText)) {
    throw new Error('Failed to parse GPX file')
  }

  const route: RouteCoordinate[] = []
  const trkptRegex = /<(?:\w+:)?trkpt\b([^>]*?)(?:\/>|>)/gi
  let match: RegExpExecArray | null
  while ((match = trkptRegex.exec(xmlText)) !== null) {
    const attrs = match[1] ?? ''
    const latitude = parseCoordinate(extractAttr(attrs, 'lat'), -90, 90, 'latitude')
    const longitude = parseCoordinate(extractAttr(attrs, 'lon'), -180, 180, 'longitude')
    route.push({ latitude, longitude })
    if (route.length > maxPoints) {
      throw new Error(`GPX file exceeds the maximum allowed ${maxPoints.toLocaleString()} track points`)
    }
  }
  return route
}

/**
 * Parses GPX XML text and computes a preview of point count and planned distance.
 */
export function parseGpxRoutePreview(
  xmlText: string,
  maxPoints = MAX_GPX_POINTS,
): GpxRoutePreview {
  const headerSample = xmlText.slice(0, HEADER_SCAN_LENGTH).toLowerCase()
  if (headerSample.includes('<!doctype') || headerSample.includes('<!entity')) {
    throw new Error('XML DOCTYPE and ENTITY declarations are not permitted')
  }

  const route =
    typeof DOMParser !== 'undefined'
      ? extractTrackPointsWithDomParser(xmlText, maxPoints)
      : extractTrackPointsFallback(xmlText, maxPoints)

  if (route.length === 0) {
    throw new Error('GPX file contains no track points')
  }

  return {
    pointCount: route.length,
    distanceKm: computeDistanceKm(route),
  }
}

/**
 * Formats a byte count for display in file selection cards.
 */
export function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  if (bytes < 1024) return `${Math.round(bytes)} B`
  const kb = bytes / 1024
  if (kb < 1024) return `${kb.toFixed(1)} KB`
  return `${(kb / 1024).toFixed(1)} MB`
}
