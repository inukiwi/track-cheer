<template>
  <div class="race-map-wrapper">
    <div ref="mapContainerRef" class="race-map-canvas" />

    <div v-if="mapError" class="map-empty-overlay">
      <m3e-chip variant="elevated">
        <m3e-icon slot="icon" name="error_outline" />
        {{ mapError }}
      </m3e-chip>
    </div>

    <div v-else-if="!hasAnyCoordinates" class="map-empty-overlay">
      <m3e-chip variant="elevated">
        <m3e-icon slot="icon" name="location_searching" />
        Waiting for GPS signal…
      </m3e-chip>
    </div>

    <div class="map-floating-controls">
      <m3e-icon-button
        id="map-follow-btn"
        aria-label="Follow athlete"
        :disabled="gpsPoints.length === 0"
        :selected="followAthlete"
        toggle
        variant="tonal"
        @click="toggleFollow"
      >
        <m3e-icon name="my_location" />
      </m3e-icon-button>
      <m3e-tooltip for="map-follow-btn" position="after">Follow athlete</m3e-tooltip>

      <m3e-icon-button
        id="map-fit-btn"
        aria-label="Fit route to view"
        :disabled="!hasAnyCoordinates"
        variant="tonal"
        @click="fitToBounds"
      >
        <m3e-icon name="fit_screen" />
      </m3e-icon-button>
      <m3e-tooltip for="map-fit-btn" position="after">Fit route</m3e-tooltip>
    </div>
  </div>
</template>

<script setup lang="ts">
import type { GeoJSONSource } from 'maplibre-gl'
import type { GpsPoint, RaceStatus, RouteCoordinate } from '@/types/race'
import {
  AttributionControl,
  LngLatBounds,
  Map as MapLibreMap,
  Marker,
  NavigationControl,
  setWorkerUrl,
} from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import 'maplibre-gl/dist/maplibre-gl.css'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

setWorkerUrl(workerUrl)

const props = defineProps<{
  plannedRoute: RouteCoordinate[]
  gpsPoints: GpsPoint[]
  status: RaceStatus
  raceStartIndex?: number | null
}>()

const LIGHT_STYLE =
  import.meta.env.VITE_MAP_STYLE_LIGHT ||
  'https://tiles.versatiles.org/assets/styles/natural/style.json'
const DARK_STYLE =
  import.meta.env.VITE_MAP_STYLE_DARK ||
  'https://tiles.versatiles.org/assets/styles/natural-dark/style.json'

const GPX_SOURCE_ID = 'gpx-route'
const GPX_CASING_LAYER_ID = 'gpx-route-casing'
const GPX_LINE_LAYER_ID = 'gpx-route-line'
const TRAVELED_SOURCE_ID = 'traveled-route'
const TRAVELED_CASING_LAYER_ID = 'traveled-route-casing'
const TRAVELED_LINE_LAYER_ID = 'traveled-route-line'

const mapContainerRef = ref<HTMLElement | null>(null)
const followAthlete = ref(true)
const hasAutoFitted = ref(false)
const mapError = ref('')

const hasAnyCoordinates = computed(
  () => props.plannedRoute.length > 0 || props.gpsPoints.length > 0,
)

let map: MapLibreMap | null = null
let styleReady = false
let resizeObserver: ResizeObserver | null = null
let colorSchemeQuery: MediaQueryList | null = null
let startMarker: Marker | null = null
let finishMarker: Marker | null = null
let athleteMarker: Marker | null = null
let athleteMarkerDotEl: HTMLElement | null = null

interface ThemeColors {
  primary: string
  onPrimary: string
  tertiary: string
  outline: string
  surface: string
  onSurface: string
}

function readCssColor(styles: CSSStyleDeclaration, prop: string, fallback: string): string {
  const val = styles.getPropertyValue(prop).trim()
  return val || fallback
}

function resolveThemeColors(): ThemeColors {
  const el = mapContainerRef.value ?? document.documentElement
  const styles = getComputedStyle(el)
  return {
    primary: readCssColor(styles, '--md-sys-color-primary', '#326941'),
    onPrimary: readCssColor(styles, '--md-sys-color-on-primary', '#ffffff'),
    tertiary: readCssColor(styles, '--md-sys-color-tertiary', '#3c6472'),
    outline: readCssColor(styles, '--md-sys-color-outline', '#727970'),
    surface: readCssColor(styles, '--md-sys-color-surface', '#ffffff'),
    onSurface: readCssColor(styles, '--md-sys-color-on-surface', '#191c19'),
  }
}

interface LineFeatureCollection {
  type: 'FeatureCollection'
  features: Array<{
    type: 'Feature'
    properties: Record<string, never>
    geometry: {
      type: 'LineString'
      coordinates: [number, number][]
    }
  }>
}

function buildLineFeatureCollection(coordinates: [number, number][]): LineFeatureCollection {
  if (coordinates.length < 2) {
    return { type: 'FeatureCollection', features: [] }
  }
  return {
    type: 'FeatureCollection',
    features: [
      {
        type: 'Feature',
        properties: {},
        geometry: {
          type: 'LineString',
          coordinates,
        },
      },
    ],
  }
}

function getPlannedGeoJson(): LineFeatureCollection {
  const coords: [number, number][] = props.plannedRoute.map((pt) => [pt.longitude, pt.latitude])
  return buildLineFeatureCollection(coords)
}

function getTraveledPoints(): GpsPoint[] {
  if (props.raceStartIndex === undefined) {
    return props.gpsPoints
  }
  if (props.raceStartIndex === null) {
    return []
  }
  return props.gpsPoints.slice(Math.max(0, props.raceStartIndex))
}

function getTraveledGeoJson(): LineFeatureCollection {
  const coords: [number, number][] = getTraveledPoints().map((pt) => [pt[2], pt[1]])
  return buildLineFeatureCollection(coords)
}

function createEndpointMarkerElement(label: string, variant: 'start' | 'finish'): HTMLElement {
  const el = document.createElement('div')
  el.className = `map-endpoint-marker map-endpoint-marker--${variant}`
  el.textContent = label
  return el
}

function createAthleteMarkerElement(): HTMLElement {
  const root = document.createElement('div')
  root.className = 'athlete-marker'
  if (props.status === 'active') {
    root.classList.add('athlete-marker--active')
  }

  const pulse = document.createElement('span')
  pulse.className = 'athlete-marker-pulse'

  const dot = document.createElement('span')
  dot.className = 'athlete-marker-dot'

  root.appendChild(pulse)
  root.appendChild(dot)
  athleteMarkerDotEl = root
  return root
}

function syncRouteLayers(): void {
  if (!map || !styleReady) return

  const gpxSource = map.getSource(GPX_SOURCE_ID) as GeoJSONSource | undefined
  if (gpxSource) {
    gpxSource.setData(getPlannedGeoJson())
  }

  const traveledSource = map.getSource(TRAVELED_SOURCE_ID) as GeoJSONSource | undefined
  if (traveledSource) {
    traveledSource.setData(getTraveledGeoJson())
  }
}

function syncMarkers(): void {
  if (!map) return

  if (props.plannedRoute.length >= 2) {
    const first = props.plannedRoute[0]!
    const last = props.plannedRoute[props.plannedRoute.length - 1]!

    if (!startMarker) {
      startMarker = new Marker({
        element: createEndpointMarkerElement('S', 'start'),
      })
        .setLngLat([first.longitude, first.latitude])
        .addTo(map)
    } else {
      startMarker.setLngLat([first.longitude, first.latitude])
    }

    if (!finishMarker) {
      finishMarker = new Marker({
        element: createEndpointMarkerElement('F', 'finish'),
      })
        .setLngLat([last.longitude, last.latitude])
        .addTo(map)
    } else {
      finishMarker.setLngLat([last.longitude, last.latitude])
    }
  } else {
    startMarker?.remove()
    startMarker = null
    finishMarker?.remove()
    finishMarker = null
  }

  if (props.gpsPoints.length >= 1) {
    const latest = props.gpsPoints[props.gpsPoints.length - 1]!
    if (!athleteMarker) {
      athleteMarker = new Marker({
        element: createAthleteMarkerElement(),
      })
        .setLngLat([latest[2], latest[1]])
        .addTo(map)
    } else {
      athleteMarker.setLngLat([latest[2], latest[1]])
    }
    athleteMarkerDotEl?.classList.toggle('athlete-marker--active', props.status === 'active')
  } else {
    athleteMarker?.remove()
    athleteMarker = null
    athleteMarkerDotEl = null
  }
}

function ensureLayers(): void {
  if (!map) return
  const colors = resolveThemeColors()

  if (!map.getSource(GPX_SOURCE_ID)) {
    map.addSource(GPX_SOURCE_ID, {
      type: 'geojson',
      data: getPlannedGeoJson(),
    })
  }
  if (!map.getLayer(GPX_CASING_LAYER_ID)) {
    map.addLayer({
      id: GPX_CASING_LAYER_ID,
      type: 'line',
      source: GPX_SOURCE_ID,
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': colors.surface,
        'line-width': 7,
        'line-opacity': 0.75,
      },
    })
  }
  if (!map.getLayer(GPX_LINE_LAYER_ID)) {
    map.addLayer({
      id: GPX_LINE_LAYER_ID,
      type: 'line',
      source: GPX_SOURCE_ID,
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': colors.tertiary,
        'line-width': 4,
        'line-dasharray': [2, 1.5],
        'line-opacity': 0.9,
      },
    })
  }

  if (!map.getSource(TRAVELED_SOURCE_ID)) {
    map.addSource(TRAVELED_SOURCE_ID, {
      type: 'geojson',
      data: getTraveledGeoJson(),
    })
  }
  if (!map.getLayer(TRAVELED_CASING_LAYER_ID)) {
    map.addLayer({
      id: TRAVELED_CASING_LAYER_ID,
      type: 'line',
      source: TRAVELED_SOURCE_ID,
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': colors.onPrimary,
        'line-width': 8,
        'line-opacity': 0.9,
      },
    })
  }
  if (!map.getLayer(TRAVELED_LINE_LAYER_ID)) {
    map.addLayer({
      id: TRAVELED_LINE_LAYER_ID,
      type: 'line',
      source: TRAVELED_SOURCE_ID,
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': colors.primary,
        'line-width': 5,
      },
    })
  }

  syncRouteLayers()
  syncMarkers()
}

function fitToBounds(): void {
  if (!map || !hasAnyCoordinates.value) return

  const bounds = new LngLatBounds()
  for (const pt of props.plannedRoute) {
    bounds.extend([pt.longitude, pt.latitude])
  }
  for (const pt of getTraveledPoints()) {
    bounds.extend([pt[2], pt[1]])
  }
  if (props.gpsPoints.length > 0) {
    const latest = props.gpsPoints[props.gpsPoints.length - 1]!
    bounds.extend([latest[2], latest[1]])
  }

  if (bounds.isEmpty()) return

  const sw = bounds.getSouthWest()
  const ne = bounds.getNorthEast()
  if (Math.abs(sw.lng - ne.lng) < 0.0002 && Math.abs(sw.lat - ne.lat) < 0.0002) {
    map.easeTo({ center: [sw.lng, sw.lat], zoom: 15, duration: 400 })
    return
  }

  map.fitBounds(bounds, {
    padding: { top: 48, right: 64, bottom: 48, left: 48 },
    maxZoom: 16,
    duration: 500,
  })
}

function toggleFollow(): void {
  followAthlete.value = !followAthlete.value
  if (followAthlete.value && map && props.gpsPoints.length > 0) {
    const latest = props.gpsPoints[props.gpsPoints.length - 1]!
    map.easeTo({
      center: [latest[2], latest[1]],
      zoom: Math.max(map.getZoom(), 14),
      duration: 500,
    })
  }
}

function handleColorSchemeChange(event: MediaQueryListEvent): void {
  if (!map) return
  styleReady = false
  map.setStyle(event.matches ? DARK_STYLE : LIGHT_STYLE)
}

onMounted(() => {
  const container = mapContainerRef.value
  if (!container) return

  colorSchemeQuery = window.matchMedia('(prefers-color-scheme: dark)')
  const initialStyle = colorSchemeQuery.matches ? DARK_STYLE : LIGHT_STYLE

  map = new MapLibreMap({
    container,
    style: initialStyle,
    center: [4.9, 52.37],
    zoom: 4,
    attributionControl: false,
    trackResize: false,
  })

  map.addControl(new NavigationControl({ showCompass: true, showZoom: true }), 'top-right')
  map.addControl(
    new AttributionControl({
      compact: true,
      customAttribution: '<a href="https://maplibre.org/" target="_blank">MapLibre</a>',
    }),
    'bottom-left',
  )
  const attribEl = container.querySelector('.maplibregl-ctrl-attrib')
  if (attribEl) {
    attribEl.classList.remove('maplibregl-compact-show')
    attribEl.removeAttribute('open')
  }

  map.on('style.load', () => {
    styleReady = true
    mapError.value = ''
    ensureLayers()
    if (!hasAutoFitted.value && hasAnyCoordinates.value) {
      hasAutoFitted.value = true
      fitToBounds()
    }
  })

  map.on('error', (event) => {
    console.error('MapLibre error:', event.error)
    if (!styleReady) {
      mapError.value = 'Unable to load map tiles'
    }
  })

  map.on('dragstart', () => {
    followAthlete.value = false
  })

  colorSchemeQuery.addEventListener('change', handleColorSchemeChange)

  const syncMapSize = (): void => {
    if (!map || container.clientWidth === 0 || container.clientHeight === 0) return
    map.resize()
    map.redraw()
  }

  resizeObserver = new ResizeObserver(syncMapSize)
  resizeObserver.observe(container)

  requestAnimationFrame(syncMapSize)
})

watch(
  () => props.plannedRoute,
  () => {
    syncRouteLayers()
    syncMarkers()
    if (
      (props.plannedRoute.length > 0 && props.gpsPoints.length === 0) ||
      (!hasAutoFitted.value && hasAnyCoordinates.value)
    ) {
      hasAutoFitted.value = true
      fitToBounds()
    }
  },
)

watch(
  () => props.gpsPoints,
  (nextPoints, prevPoints) => {
    syncRouteLayers()
    syncMarkers()

    if (!hasAutoFitted.value && nextPoints.length > 0) {
      hasAutoFitted.value = true
      fitToBounds()
      return
    }

    if (
      followAthlete.value &&
      map &&
      nextPoints.length > (prevPoints?.length ?? 0) &&
      nextPoints.length > 0
    ) {
      const latest = nextPoints[nextPoints.length - 1]!
      map.easeTo({ center: [latest[2], latest[1]], duration: 500 })
    }
  },
)

watch(
  () => props.raceStartIndex,
  () => {
    syncRouteLayers()
  },
)

watch(
  () => props.status,
  () => {
    athleteMarkerDotEl?.classList.toggle('athlete-marker--active', props.status === 'active')
  },
)

onBeforeUnmount(() => {
  styleReady = false
  resizeObserver?.disconnect()
  resizeObserver = null

  colorSchemeQuery?.removeEventListener('change', handleColorSchemeChange)
  colorSchemeQuery = null

  startMarker?.remove()
  finishMarker?.remove()
  athleteMarker?.remove()
  startMarker = null
  finishMarker = null
  athleteMarker = null
  athleteMarkerDotEl = null

  map?.remove()
  map = null
})
</script>

<style scoped>
.race-map-wrapper {
  position: relative;
  flex: 1 1 auto;
  width: 100%;
  height: 100%;
  min-height: 22rem;
  overflow: hidden;
  border-radius: calc(
    var(--m3e-card-shape, var(--md-sys-shape-corner-medium)) -
      var(--m3e-outlined-card-outline-thickness, var(--m3e-card-outline-thickness, 1px))
  );
}

.race-map-canvas {
  position: absolute;
  inset: 0;
  border-radius: inherit;
}

.map-empty-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  pointer-events: none;
  z-index: 2;
}

.map-floating-controls {
  position: absolute;
  left: 0.75rem;
  top: 0.75rem;
  z-index: 2;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

:deep(.map-endpoint-marker) {
  width: 1.5rem;
  height: 1.5rem;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.75rem;
  font-weight: 700;
  border: 2px solid var(--md-sys-color-on-primary, #ffffff);
  box-shadow: 0 2px 6px rgb(0 0 0 / 0.25);
}

:deep(.map-endpoint-marker--start) {
  background-color: var(--md-sys-color-secondary, #506352);
  color: var(--md-sys-color-on-secondary, #ffffff);
}

:deep(.map-endpoint-marker--finish) {
  background-color: var(--md-sys-color-tertiary, #3c6472);
  color: var(--md-sys-color-on-tertiary, #ffffff);
}

:deep(.athlete-marker) {
  position: relative;
  width: 1.5rem;
  height: 1.5rem;
  display: flex;
  align-items: center;
  justify-content: center;
}

:deep(.athlete-marker-dot) {
  position: relative;
  width: 1rem;
  height: 1rem;
  border-radius: 50%;
  background-color: var(--md-sys-color-primary, #326941);
  border: 3px solid var(--md-sys-color-on-primary, #ffffff);
  box-shadow: 0 2px 8px rgb(0 0 0 / 0.35);
}

:deep(.athlete-marker-pulse) {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background-color: var(--md-sys-color-primary, #326941);
  opacity: 0;
}

:deep(.athlete-marker--active .athlete-marker-pulse) {
  animation: athlete-pulse 2s ease-out infinite;
}

@keyframes athlete-pulse {
  0% {
    transform: scale(0.7);
    opacity: 0.55;
  }
  100% {
    transform: scale(2.2);
    opacity: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  :deep(.athlete-marker--active .athlete-marker-pulse) {
    animation: none;
  }
}

@media (max-width: 767.98px) {
  .race-map-wrapper {
    min-height: 18rem;
  }
}
</style>
