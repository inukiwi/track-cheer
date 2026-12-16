import type {
  GpsPoint,
  HeartRatePoint,
  Race,
  RaceCreatePayload,
  RaceStatus,
  RaceTelemetryPayload,
  RaceUpdatePayload,
  RaceViewerEvent,
  ViewerConnectionState,
} from '@/types/race'
import { authFetch, handleResponse } from '@/services/api'
import { calculateRouteDistanceKm } from '@/utils/raceMetrics'

const BASE_URL = '/api/race'
const MAX_RECONNECT_DELAY_MS = 15_000
const BASE_RECONNECT_DELAY_MS = 1_000
const WS_CLOSE_RACE_NOT_FOUND = 4004
const WS_CLOSE_POLICY_VIOLATION = 1008

export interface RaceViewerConnectionOptions {
  onEvent: (event: RaceViewerEvent) => void
  onStateChange?: (state: ViewerConnectionState) => void
  onReconnect?: () => void
}

function parseViewerEvent(raw: string): RaceViewerEvent | null {
  try {
    const data = JSON.parse(raw) as Record<string, unknown>
    if (!data || typeof data !== 'object' || typeof data.type !== 'string') {
      return null
    }

    switch (data.type) {
      case 'status':
        if (
          data.status === 'inactive' ||
          data.status === 'active' ||
          data.status === 'finished'
        ) {
          return { type: 'status', status: data.status as RaceStatus }
        }
        return null
      case 'gps_batch': {
        if (!Array.isArray(data.points)) return null
        const points: GpsPoint[] = []
        for (const item of data.points) {
          if (
            Array.isArray(item) &&
            item.length >= 3 &&
            typeof item[0] === 'number' &&
            typeof item[1] === 'number' &&
            typeof item[2] === 'number'
          ) {
            points.push([item[0], item[1], item[2]])
          }
        }
        return { type: 'gps_batch', points }
      }
      case 'hr_batch': {
        if (!Array.isArray(data.points)) return null
        const points: HeartRatePoint[] = []
        for (const item of data.points) {
          if (
            Array.isArray(item) &&
            item.length >= 2 &&
            typeof item[0] === 'number' &&
            typeof item[1] === 'number'
          ) {
            points.push([item[0], item[1]])
          }
        }
        return { type: 'hr_batch', points }
      }
      case 'battery':
        return {
          type: 'battery',
          timestamp: typeof data.timestamp === 'number' ? data.timestamp : null,
          wearable_battery_pct:
            typeof data.wearable_battery_pct === 'number' ? data.wearable_battery_pct : null,
          phone_battery_pct:
            typeof data.phone_battery_pct === 'number' ? data.phone_battery_pct : null,
        }
      default:
        return null
    }
  } catch {
    return null
  }
}

export const raceService = {
  async listRaces(): Promise<Race[]> {
    return authFetch<Race[]>(`${BASE_URL}/`)
  },

  async getRace(raceUid: string): Promise<Race> {
    const response = await fetch(`${BASE_URL}/${encodeURIComponent(raceUid)}`)
    return handleResponse<Race>(response)
  },

  async getRaceByUsernameAndSlug(username: string, slug: string): Promise<Race> {
    const normalizedUsername = username.trim().toLowerCase()
    const normalizedSlug = slug.trim().toLowerCase()
    const response = await fetch(
      `/api/user/${encodeURIComponent(normalizedUsername)}/race/${encodeURIComponent(normalizedSlug)}`,
    )
    return handleResponse<Race>(response)
  },

  async getRaceTelemetry(
    raceUid: string,
    options?: { sinceGpsTs?: number | null; sinceHrTs?: number | null },
  ): Promise<RaceTelemetryPayload> {
    const params = new URLSearchParams()
    if (options?.sinceGpsTs != null) {
      params.set('since_gps_ts', String(options.sinceGpsTs))
    }
    if (options?.sinceHrTs != null) {
      params.set('since_hr_ts', String(options.sinceHrTs))
    }
    const query = params.toString()
    const url = `${BASE_URL}/${encodeURIComponent(raceUid)}/live${query ? `?${query}` : ''}`
    const response = await fetch(url)
    return handleResponse<RaceTelemetryPayload>(response)
  },

  async createRace(payload: RaceCreatePayload): Promise<Race> {
    const body: RaceCreatePayload = {}
    const trimmedName = payload.name?.trim()
    if (trimmedName) {
      body.name = trimmedName
    }
    if (payload.session_type !== undefined) {
      body.session_type = payload.session_type
    }
    if (payload.scheduled_start_at !== undefined) {
      body.scheduled_start_at = payload.scheduled_start_at
    }
    return authFetch<Race>(`${BASE_URL}/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  },

  async updateRace(raceUid: string, payload: RaceUpdatePayload): Promise<Race> {
    const body: RaceUpdatePayload = {}
    if (payload.name !== undefined) {
      body.name = payload.name.trim()
    }
    if (payload.status !== undefined) {
      body.status = payload.status
    }
    if (payload.scheduled_start_at !== undefined) {
      body.scheduled_start_at = payload.scheduled_start_at
    }
    return authFetch<Race>(`${BASE_URL}/${encodeURIComponent(raceUid)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  },

  async uploadRaceGpx(raceUid: string, file: File): Promise<Race> {
    const formData = new FormData()
    formData.append('file', file, file.name)
    return authFetch<Race>(`${BASE_URL}/${encodeURIComponent(raceUid)}/gpx`, {
      method: 'POST',
      body: formData,
    })
  },

  async deleteRaceGpx(raceUid: string): Promise<Race> {
    return authFetch<Race>(`${BASE_URL}/${encodeURIComponent(raceUid)}/gpx`, {
      method: 'DELETE',
    })
  },

  async deleteRace(raceUid: string): Promise<void> {
    return authFetch<void>(`${BASE_URL}/${encodeURIComponent(raceUid)}`, {
      method: 'DELETE',
    })
  },

  connectRaceViewer(
    raceUid: string,
    options: RaceViewerConnectionOptions,
  ): { close: () => void } {
    let closedByCaller = false
    let hasConnectedOnce = false
    let reconnectAttempt = 0
    let reconnectTimer: number | null = null
    let socket: WebSocket | null = null

    const setState = (state: ViewerConnectionState) => {
      options.onStateChange?.(state)
    }

    const connect = () => {
      if (closedByCaller) return
      setState(hasConnectedOnce ? 'reconnecting' : 'connecting')

      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const url = `${protocol}//${window.location.host}/ws/viewer/${encodeURIComponent(raceUid)}`
      const ws = new WebSocket(url)
      socket = ws

      ws.addEventListener('open', () => {
        if (closedByCaller) {
          ws.close()
          return
        }
        const isReconnect = hasConnectedOnce
        hasConnectedOnce = true
        reconnectAttempt = 0
        setState('connected')
        if (isReconnect) {
          options.onReconnect?.()
        }
      })

      ws.addEventListener('message', (event) => {
        if (typeof event.data !== 'string') return
        const parsed = parseViewerEvent(event.data)
        if (parsed) {
          options.onEvent(parsed)
        }
      })

      ws.addEventListener('close', (event) => {
        if (socket === ws) {
          socket = null
        }
        if (
          closedByCaller ||
          event.code === WS_CLOSE_RACE_NOT_FOUND ||
          event.code === WS_CLOSE_POLICY_VIOLATION
        ) {
          setState('disconnected')
          return
        }

        setState('reconnecting')
        const delayMs = Math.min(
          MAX_RECONNECT_DELAY_MS,
          BASE_RECONNECT_DELAY_MS * 2 ** reconnectAttempt,
        )
        reconnectAttempt += 1
        reconnectTimer = window.setTimeout(() => {
          reconnectTimer = null
          connect()
        }, delayMs)
      })
    }

    connect()

    return {
      close() {
        closedByCaller = true
        if (reconnectTimer !== null) {
          window.clearTimeout(reconnectTimer)
          reconnectTimer = null
        }
        if (
          socket &&
          (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)
        ) {
          socket.close()
        }
        socket = null
        setState('disconnected')
      },
    }
  },

  calculateRouteDistanceKm,
}
