import asyncio
import json
from datetime import datetime

from simplification.cutil import simplify_coords_idx


def simplify_gps_track(
    gps_points: list[tuple[int, float, float]],
    epsilon: float = 0.00001,
) -> list[tuple[int, float, float]]:
    """Reduce dense GPS coordinate sequences using Ramer-Douglas-Peucker simplification."""
    if len(gps_points) <= 2:
        return gps_points
    reduced_idx = simplify_coords_idx([list(pt[1:3]) for pt in gps_points], epsilon)
    return [gps_points[i] for i in reduced_idx]


def compress_heart_rate_series(hr_points: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Drop intermediate heart rate points whose BPM matches both immediate neighbors."""
    if len(hr_points) <= 2:
        return hr_points
    compressed: list[tuple[int, int]] = []
    last_idx = len(hr_points) - 1
    for i, pt in enumerate(hr_points):
        if i == 0 or i == last_idx or pt[1] != hr_points[i - 1][1] or pt[1] != hr_points[i + 1][1]:
            compressed.append(pt)
    return compressed


async def prepare_telemetry_batch(
    gps_points: list[tuple[int, float, float]],
    hr_points: list[tuple[int, int]],
) -> tuple[list[tuple[int, float, float]], list[tuple[int, int]]]:
    """Sort incoming GPS/HR points by timestamp and apply track/series reduction."""
    sorted_gps = sorted(gps_points, key=lambda pt: pt[0])
    sorted_hr = sorted(hr_points, key=lambda pt: pt[0])

    if len(sorted_gps) > 200:
        reduced_gps = await asyncio.to_thread(simplify_gps_track, sorted_gps)
    else:
        reduced_gps = simplify_gps_track(sorted_gps)

    reduced_hr = compress_heart_rate_series(sorted_hr)
    return reduced_gps, reduced_hr


def build_status_event(status: str) -> str:
    """Serialize a race status WebSocket event."""
    return json.dumps({"type": "status", "status": status})


def build_telemetry_events(
    previous_status: str,
    new_status: str,
    gps_points: list[tuple[int, float, float]],
    hr_points: list[tuple[int, int]],
    last_telemetry_at: datetime | None,
    wearable_battery_pct: int | None,
    phone_battery_pct: int | None,
) -> list[str]:
    """Serialize live status, GPS, heart-rate, and battery updates for WebSocket viewers."""
    events: list[str] = []
    if previous_status != new_status:
        events.append(build_status_event(new_status))

    for ts, lat, lon in gps_points:
        events.append(json.dumps({"type": "gps", "timestamp": ts, "lat": lat, "lon": lon}))

    for ts, bpm in hr_points:
        events.append(json.dumps({"type": "hr", "timestamp": ts, "bpm": bpm}))

    if wearable_battery_pct is not None or phone_battery_pct is not None:
        battery_ts = int(last_telemetry_at.timestamp() * 1000) if last_telemetry_at else None
        events.append(
            json.dumps(
                {
                    "type": "battery",
                    "timestamp": battery_ts,
                    "wearable_battery_pct": wearable_battery_pct,
                    "phone_battery_pct": phone_battery_pct,
                }
            )
        )

    return events
