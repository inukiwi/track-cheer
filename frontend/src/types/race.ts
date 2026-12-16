export type RaceStatus = 'inactive' | 'active' | 'finished'
export type RaceSessionType = 'race' | 'practice'

export const MAX_RACE_NAME_LENGTH = 255

export interface RaceCreatePayload {
  name?: string
  session_type?: RaceSessionType
  scheduled_start_at?: string | null
}

export interface RaceUpdatePayload {
  name?: string
  status?: RaceStatus
  scheduled_start_at?: string | null
}

export interface GpxRoutePreview {
  pointCount: number
  distanceKm: number | null
}

export interface RouteCoordinate {
  latitude: number
  longitude: number
}

export type GpsPoint = [timestamp: number, latitude: number, longitude: number]
export type HeartRatePoint = [timestamp: number, bpm: number]

export interface Race {
  uid: string
  slug: string
  name: string
  session_type?: RaceSessionType
  status: RaceStatus
  scheduled_start_at?: string | null
  created_at?: string | null
  last_telemetry_at?: string | null
  wearable_battery_pct?: number | null
  phone_battery_pct?: number | null
  user_uid?: string | null
  username?: string | null
  user_display_name?: string | null
  route: RouteCoordinate[]
}

export interface RaceTelemetryPayload {
  gps_data: GpsPoint[]
  hr_data: HeartRatePoint[]
  wearable_battery_pct?: number | null
  phone_battery_pct?: number | null
  total_gps_count: number
  total_hr_count: number
}

export type RaceViewerEvent =
  | { type: 'status'; status: RaceStatus }
  | { type: 'gps_batch'; points: GpsPoint[] }
  | { type: 'hr_batch'; points: HeartRatePoint[] }
  | {
      type: 'battery'
      timestamp: number | null
      wearable_battery_pct: number | null
      phone_battery_pct: number | null
    }

export type ViewerConnectionState = 'connecting' | 'connected' | 'reconnecting' | 'disconnected'

export type RaceStartDetectionStrategy = 'route' | 'kinematic'

export interface RaceStartDetection {
  hasStarted: boolean
  startIndex: number | null
  startTimeMs: number | null
  strategy: RaceStartDetectionStrategy | null
}

export interface RaceMetrics {
  hasStarted: boolean
  detectedStartIndex: number | null
  detectedStartMs: number | null
  currentHeartRate: number | null
  averageHeartRate: number | null
  distanceCoveredKm: number
  plannedDistanceKm: number | null
  progressPct: number | null
  currentPaceSecPerKm: number | null
  averagePaceSecPerKm: number | null
  elapsedMs: number | null
  projectedTotalMs: number | null
  projectedFinishAtMs: number | null
}

export type RaceMilestoneKind = 'start' | 'split' | 'halfway' | 'finish'
export type RaceMilestoneStatus = 'reached' | 'upcoming'

export interface RaceMilestone {
  id: string
  label: string
  distanceKm: number
  kind: RaceMilestoneKind
  status: RaceMilestoneStatus
  elapsedMs: number | null
  clockTimeMs: number | null
  splitPaceSecPerKm: number | null
}
