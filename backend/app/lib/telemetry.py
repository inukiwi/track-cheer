import json
from collections.abc import Sequence
from datetime import datetime

WS_TELEMETRY_CHUNK_SIZE = 500
DEFAULT_MAX_MISSING_SEQS = 200


def normalize_telemetry_batch(
    gps_points: list[tuple[int, float, float]],
    hr_points: list[tuple[int, int]],
) -> tuple[list[tuple[int, float, float]], list[tuple[int, int]]]:
    """
    Deduplicate intra-batch timestamp collisions (last-write-wins) and sort points
    chronologically without dropping distinct timestamps.
    """
    gps_by_ts: dict[int, tuple[int, float, float]] = {}
    for pt in gps_points:
        gps_by_ts[pt[0]] = pt

    hr_by_ts: dict[int, tuple[int, int]] = {}
    for pt in hr_points:
        hr_by_ts[pt[0]] = pt

    sorted_gps = [gps_by_ts[ts] for ts in sorted(gps_by_ts)]
    sorted_hr = [hr_by_ts[ts] for ts in sorted(hr_by_ts)]
    return sorted_gps, sorted_hr


def compute_sequence_gaps(
    seqs: Sequence[int],
    max_missing: int = DEFAULT_MAX_MISSING_SEQS,
) -> tuple[int, list[int], bool]:
    """
    Compute (highest_contiguous_seq, missing_seqs, truncated) from positive sequence numbers.
    Bounds missing_seqs length to max_missing without allocating large intermediate ranges.
    """
    if not seqs:
        return 0, [], False

    sorted_seqs = sorted(set(seqs))
    expected = 1
    highest_contiguous = 0
    missing: list[int] = []
    truncated = False

    for seq in sorted_seqs:
        if seq < 1:
            continue
        if seq == expected:
            if not missing:
                highest_contiguous = seq
            expected += 1
        elif seq > expected:
            gap_count = seq - expected
            if len(missing) < max_missing:
                remaining = max_missing - len(missing)
                take = min(gap_count, remaining)
                missing.extend(range(expected, expected + take))
                if gap_count > remaining:
                    truncated = True
            else:
                truncated = True
            expected = seq + 1

    return highest_contiguous, missing, truncated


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
    chunk_size: int = WS_TELEMETRY_CHUNK_SIZE,
) -> list[str]:
    """Serialize live status, batched GPS/heart-rate, and battery updates for WebSocket viewers."""
    events: list[str] = []
    if previous_status != new_status:
        events.append(build_status_event(new_status))

    for offset in range(0, len(gps_points), chunk_size):
        chunk = gps_points[offset : offset + chunk_size]
        events.append(
            json.dumps(
                {
                    "type": "gps_batch",
                    "points": [[ts, lat, lon] for ts, lat, lon in chunk],
                }
            )
        )

    for offset in range(0, len(hr_points), chunk_size):
        chunk = hr_points[offset : offset + chunk_size]
        events.append(
            json.dumps(
                {
                    "type": "hr_batch",
                    "points": [[ts, bpm] for ts, bpm in chunk],
                }
            )
        )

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
