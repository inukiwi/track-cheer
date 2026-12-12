import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import {
  formatFileSize,
  isGpxFilename,
  MAX_GPX_FILE_SIZE_BYTES,
  parseGpxRoutePreview,
  validateGpxFile,
} from '../gpx.ts'

describe('isGpxFilename', () => {
  it('accepts .gpx case-insensitively and rejects other names', () => {
    assert.equal(isGpxFilename('marathon.gpx'), true)
    assert.equal(isGpxFilename('TRAIL.GPX'), true)
    assert.equal(isGpxFilename('route.txt'), false)
    assert.equal(isGpxFilename(''), false)
    assert.equal(isGpxFilename(null), false)
  })
})

describe('validateGpxFile', () => {
  it('validates extension, non-empty size, and max byte size', () => {
    assert.equal(validateGpxFile({ name: 'course.gpx', size: 1024 }), null)
    assert.match(validateGpxFile({ name: 'course.kml', size: 1024 }) ?? '', /Invalid file format/)
    assert.match(validateGpxFile({ name: 'course.gpx', size: 0 }) ?? '', /empty/)
    assert.match(
      validateGpxFile({ name: 'course.gpx', size: MAX_GPX_FILE_SIZE_BYTES + 1 }) ?? '',
      /10 MB/,
    )
  })
})

describe('parseGpxRoutePreview', () => {
  it('computes point count and distance for valid GPX tracks', () => {
    const gpx = `<?xml version="1.0" encoding="UTF-8"?>
      <gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">
        <trk><trkseg>
          <trkpt lat="52.0000" lon="4.3000"><ele>1</ele></trkpt>
          <trkpt lat='52.0100' lon='4.3000' />
        </trkseg></trk>
      </gpx>`
    const preview = parseGpxRoutePreview(gpx)
    assert.equal(preview.pointCount, 2)
    assert.equal(preview.distanceKm, 1.1)
  })

  it('handles namespaced tags and single-point tracks', () => {
    const gpx = `<gpx:gpx xmlns:gpx="http://www.topografix.com/GPX/1/1">
      <gpx:trk><gpx:trkseg>
        <gpx:trkpt lon="4.3" lat="52.0" />
      </gpx:trkseg></gpx:trk>
    </gpx:gpx>`
    const preview = parseGpxRoutePreview(gpx)
    assert.equal(preview.pointCount, 1)
    assert.equal(preview.distanceKm, null)
  })

  it('rejects DOCTYPE/ENTITY declarations, empty tracks, malformed XML, and invalid coordinates', () => {
    assert.throws(
      () => parseGpxRoutePreview('<!DOCTYPE foo><gpx><trk><trkseg><trkpt lat="1" lon="1"/></trkseg></trk></gpx>'),
      /DOCTYPE/,
    )
    assert.throws(
      () => parseGpxRoutePreview('<!ENTITY x "y"><gpx><trk><trkseg><trkpt lat="1" lon="1"/></trkseg></trk></gpx>'),
      /ENTITY/,
    )
    assert.throws(
      () => parseGpxRoutePreview('<gpx><trk><trkseg></trkseg></trk></gpx>'),
      /no track points/,
    )
    assert.throws(() => parseGpxRoutePreview('not xml at all'), /parse GPX/)
    assert.throws(
      () => parseGpxRoutePreview('<gpx><trk><trkseg><trkpt lat="95" lon="4.3"/></trkseg></trk></gpx>'),
      /out of range/,
    )
  })
})

describe('formatFileSize', () => {
  it('formats bytes, kilobytes, and megabytes', () => {
    assert.equal(formatFileSize(0), '0 B')
    assert.equal(formatFileSize(512), '512 B')
    assert.equal(formatFileSize(2048), '2.0 KB')
    assert.equal(formatFileSize(1.5 * 1024 * 1024), '1.5 MB')
  })
})
