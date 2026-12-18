# Client Integration Guide

This guide explains how to build a tracking client that streams live telemetry to Track & Cheer and delivers spectator cheers back to the athlete.

## Overview

Authentication is handled via OAuth2, a typical wearable app might use a companion app to help with the login process and sync the credentials to the wearable.

A companion app can also be useful if a wearable has no means of an internet connection.

1. The wearable can list or create sessions via `GET /api/race/` or `POST /api/race/`.
2. A session will automatically start as soon as telemetry data is sent.
3. Periodically send sequenced telemetry batches to `POST /api/race/{race_uid}/telemetry`. The response includes `pending_messages` (any unacknowledged cheers for that race).
4. Fetch any audio cheer files via `audio_url`, display/play the cheers to the athlete, and acknowledge them in the next telemetry batch (`acked_cheer_ids`) or via `POST /api/race/{race_uid}/cheers/ack`.
5. When finished, set the session status to `finished` via `PUT /api/race/{race_uid}/status`.

Two URL details to keep in mind before writing your HTTP client:

- Keep trailing slashes on collection routes (`/api/race/`, `/api/race/{race_uid}/cheers/`). FastAPI redirects missing trailing slashes with `307`, and many HTTP libraries drop the `Authorization` header when following redirects.

## Authentication

### Login

`POST /api/auth/login`

```json
{
  "email": "runner@example.com",
  "password": "your-password"
}
```

Response (`200 OK`):

```json
{
  "access_token": "...",
  "refresh_token": "...",
  "token_type": "bearer"
}
```

Send the access token on all protected requests:

```http
Authorization: Bearer <access_token>
```

Default token lifetimes are 30 minutes for `access_token` and 30 days for `refresh_token`. If email verification is enabled on the server and the account is not verified yet, login fails with `403` (`EMAIL_NOT_VERIFIED`).

### Refreshing tokens

`POST /api/auth/refresh`

```json
{
  "refresh_token": "<current_refresh_token>"
}
```

Returns a fresh `{"access_token", "refresh_token", "token_type"}` pair.

> **Important:** Refresh tokens are single-use and rotated on every call. If a client sends a refresh token that has already been rotated, the server treats it as token reuse and immediately revokes **all** active refresh tokens for that user. Always persist the new `refresh_token` atomically before discarding the old one, and serialize refresh calls if multiple tasks share one session.

### Logout

`POST /api/auth/logout` with `{"refresh_token": "..."}` revokes the refresh token and returns `204 No Content`.

Note that auth endpoints are rate-limited per IP (default: 10 requests per 60 seconds).

## Managing Race & Practice Sessions

### List sessions

`GET /api/race/` returns an array of sessions owned by the authenticated user (`uid`, `slug`, `name`, `session_type`, `status`, `scheduled_start_at`, `last_telemetry_at`, `route`, etc.).

### Create a session

`POST /api/race/`

```json
{
  "session_type": "race",
  "name": "City Half Marathon",
  "scheduled_start_at": "2026-10-12T08:00:00Z"
}
```

- `session_type`: `"race"` (default) or `"practice"`.
- `name`: optional non-blank string (max 255 chars). Defaults to `"Untitled Race"` or `"Practice Session"`.
- `scheduled_start_at`: optional timezone-aware ISO 8601 timestamp (stored in UTC). Must be omitted or `null` when `session_type` is `"practice"`.
- Practice sessions are automatically deleted after `practice_retention_hours` of inactivity (default: 24 hours).

### Update status

`PUT /api/race/{race_uid}/status` (or `PATCH /api/race/{race_uid}/status`)

```json
{
  "status": "finished"
}
```

Valid values are `"inactive"`, `"active"`, and `"finished"`.

Status lifecycle:

- New sessions start as `"inactive"`.
- Submitting a new telemetry batch automatically transitions `"inactive"` to `"active"` (and triggers one-time "race started" notifications to subscribers, if enabled).
- If an `"active"` session receives no new telemetry for `telemetry_timeout_seconds` (default: 900 seconds / 15 minutes), a background job sets it back to `"inactive"`. Sending telemetry later reactivates it.
- Setting `"finished"` stops automatic reactivation while still allowing you to flush any remaining buffered telemetry batches.

### Planned GPX route (optional)

You can upload or clear a planned route with `POST /api/race/{race_uid}/gpx` (`multipart/form-data` with field `file` ending in `.gpx`) and `DELETE /api/race/{race_uid}/gpx`.

## Streaming Telemetry

`POST /api/race/{race_uid}/telemetry`

This endpoint is idempotent per `batch_id`, tracks gaps per `client_session_id` and `seq`, updates device battery levels, optionally acknowledges cheers, and returns any pending cheers.

### Request format

```json
{
  "batch_id": "2c8d3f2e-6d54-4a47-9f36-6d7b931a1f10",
  "client_session_id": "watch-session-20261012-0800",
  "seq": 1,
  "gps_data": [
    [1791792001000, 48.856614, 2.352222],
    [1791792005000, 48.856720, 2.352410]
  ],
  "hr_data": [
    [1791792001000, 148],
    [1791792005000, 152]
  ],
  "wearable_battery_pct": 87,
  "phone_battery_pct": 74,
  "acked_cheer_ids": [
    "9a7f34b1-38c0-4f9b-b5c9-2c1d6b8e0a11"
  ]
}
```

Field rules:

- `batch_id` (UUID, required): Unique per logical batch. **Keep the exact same `batch_id` when retrying a failed or timed-out upload.**
- `client_session_id` (string, 1–64 non-blank chars, required): Identifier for this recording run on the client (for example, generated when the athlete starts tracking). `seq` is scoped to `(race_uid, client_session_id)`.
- `seq` (integer >= 1, required): Monotonically increasing sequence number (`1, 2, 3, ...`) for the given `client_session_id`.
- `gps_data`: Array of `[timestamp, latitude, longitude]`.
  - `timestamp`: Non-negative integer. Use **Unix epoch milliseconds** consistently across `gps_data` and `hr_data`.
  - `latitude`: Finite float in `[-90, 90]`.
  - `longitude`: Finite float in `[-180, 180]`.
- `hr_data`: Array of `[timestamp, bpm]`.
  - `timestamp`: Non-negative integer (Unix epoch milliseconds).
  - `bpm`: Integer in `[0, 300]`.
- `wearable_battery_pct`, `phone_battery_pct`: Optional integers in `[0, 100]`. Omit or send `null` if unavailable; sending `null` leaves the previously stored value unchanged.
- `acked_cheer_ids`: Optional array of cheer UUIDs to mark delivered (max 500 per request). Previously acknowledged cheers do not have to be acknowledged again.

Batch limits and deduplication:

- `gps_data` and `hr_data` may each contain up to `max_telemetry_batch_size` points (default: `5000`).
- Empty `gps_data` and `hr_data` arrays are valid — useful for heartbeats, battery-only updates, or acknowledging/polling cheers while stationary.
- Within a batch, points are sorted chronologically and duplicate timestamps use last-write-wins.
- Across batches for the same race, duplicate timestamps are ignored (`ON CONFLICT DO NOTHING`) and not re-broadcast to WebSocket viewers.

### Response format

```json
{
  "status": "ok",
  "batch_id": "2c8d3f2e-6d54-4a47-9f36-6d7b931a1f10",
  "client_session_id": "watch-session-20261012-0800",
  "seq": 1,
  "duplicate": false,
  "gps_inserted": 2,
  "hr_inserted": 2,
  "highest_contiguous_seq": 1,
  "missing_seqs": [],
  "missing_seqs_truncated": false,
  "last_gps_timestamp": 1791792005000,
  "last_hr_timestamp": 1791792005000,
  "pending_messages": [
    {
      "id": "b1f2c3d4-1111-2222-3333-444455556666",
      "race_uid": "f8a1b2c3-0000-1111-2222-333344445555",
      "sender_name": "Alex",
      "message_text": "Keep pushing!",
      "audio_url": null,
      "timestamp": "2026-10-12T08:15:10.123456Z",
      "is_delivered": false
    }
  ]
}
```

Key response behaviors:

- **Idempotent retries**: If `batch_id` was already accepted for this race, the server skips point insertion and WebSocket broadcast, returns `200 OK` with `"duplicate": true` (`gps_inserted: 0`, `hr_inserted: 0`), and still processes `acked_cheer_ids` and returns current `pending_messages`.
- **Sequence conflicts**: If you reuse `(client_session_id, seq)` with a *different* `batch_id`, the server rejects the request with `409 Conflict` (`TELEMETRY_SEQUENCE_CONFLICT`).
- **Gap reporting**: `highest_contiguous_seq` is the highest `seq` received with no earlier gaps (`0` if `seq: 1` is missing). `missing_seqs` lists missing sequence numbers (capped at 200 entries; `missing_seqs_truncated: true` if more are missing).

## Offline Buffering & Sync Reconciliation

For reliable tracking over spotty cellular connections:

1. Assign `(client_session_id, seq, batch_id)` and persist the batch to local storage **before** attempting the HTTP upload.
2. Send batches every few seconds (for example, 10-30 seconds).
3. On network errors, timeouts, or `5xx`/`429` responses, retry with backoff using the **same** `batch_id`, `client_session_id`, and `seq`.
4. Only delete a buffered batch locally after receiving `200 OK` (with either `duplicate: false` or `duplicate: true`).

If the client restarts or needs to reconcile state with the server, call:

`GET /api/race/{race_uid}/telemetry/sync` (optionally `?client_session_id=<id>`)

Example response:

```json
{
  "race_uid": "f8a1b2c3-0000-1111-2222-333344445555",
  "status": "active",
  "last_telemetry_at": "2026-10-12T08:15:12Z",
  "gps_count": 420,
  "hr_count": 420,
  "last_gps_timestamp": 1791792005000,
  "last_hr_timestamp": 1791792005000,
  "sessions": [
    {
      "client_session_id": "watch-session-20261012-0800",
      "batch_count": 12,
      "max_seq": 13,
      "highest_contiguous_seq": 10,
      "missing_seqs": [11],
      "missing_seqs_truncated": false
    }
  ]
}
```

Use `max_seq` / `missing_seqs` to determine which locally persisted batches still need to be uploaded and which `seq` to assign next. (`missing_seqs` in `/telemetry/sync` is capped at 500 entries.)

## Receiving & Acknowledging Cheers

Pending cheers are returned in `pending_messages` on every `POST /api/race/{race_uid}/telemetry` call. If you want to fetch cheers without submitting telemetry, call:

`GET /api/race/{race_uid}/cheers/`

Both endpoints return cheers with `is_delivered: false` ordered by timestamp ascending. Neither endpoint marks cheers as delivered automatically — delivery is **at-least-once** until your client acknowledges them.

Each cheer object has:

- `id`: UUID of the cheer.
- `race_uid`: Race UUID.
- `sender_name`: Supporter name (defaults to `"Supporter"`).
- `message_text`: Cheer text, or `null` for audio cheers.
- `audio_url`: Relative path such as `/api/race/{race_uid}/cheers/audio/{cheer_id}`, or `null` for text cheers.
- `timestamp`: UTC creation timestamp.
- `is_delivered`: Boolean.

### Audio cheers

When `audio_url` is present:

1. Download the audio using `GET {base_url}{audio_url}` with your `Authorization: Bearer <access_token>` header.
2. The file is served as `audio/ogg` (Ogg/Opus or Ogg/Vorbis; default limits are 30 seconds and 500 KB).
3. Play it to the athlete before acknowledging, or cache it locally first so an intermittent network failure does not lose the recording.

### Acknowledging cheers

Because `pending_messages` returns all unacknowledged cheers on every telemetry response, deduplicate locally by `id` so you do not display or play the same cheer twice while waiting to acknowledge.

Once delivered to the athlete, acknowledge the cheer IDs in either of two ways:

- Include them in `acked_cheer_ids` on your next `POST /api/race/{race_uid}/telemetry` request (preferred; saves a round trip).
- Call `POST /api/race/{race_uid}/cheers/ack` directly:

```json
{
  "cheer_ids": ["b1f2c3d4-1111-2222-3333-444455556666"]
}
```

Response (`200 OK`): `{"acked_count": 1}`.

## Server Config & Error Handling

### Inspecting server limits

`GET /api/config` (unauthenticated) returns the server's active limits and capabilities, including `practice_retention_hours`, `cheer_text_max_length`, `cheer_audio_max_duration_seconds`, `cheer_audio_max_file_size_bytes`, `gpx_max_file_size_bytes`, and `gpx_max_points`. (The telemetry batch cap, `max_telemetry_batch_size`, defaults to `5000` and is only exposed to admins via `/api/admin/settings`.)

### Error responses

All errors follow a consistent JSON shape:

```json
{
  "detail": "Sequence number already used by a different batch_id",
  "code": "TELEMETRY_SEQUENCE_CONFLICT",
  "request_id": "7f3c8e2a-..."
}
```

`422` validation errors also include an `errors` array of `{"field", "message"}` items.

Common status codes and `code` values a client should handle:

- `401 INVALID_CREDENTIALS` / `INVALID_REFRESH_TOKEN`: Refresh the access token; if refresh fails, prompt the user to log in again.
- `403 EMAIL_NOT_VERIFIED`: User must verify their email address before signing in.
- `403 RACE_ACCESS_DENIED`: Authenticated user does not own `race_uid`.
- `404 RACE_NOT_FOUND` / `AUDIO_NOT_FOUND`: Session or audio file was deleted (for example, an expired practice session). Stop retrying that session.
- `409 TELEMETRY_SEQUENCE_CONFLICT`: `(client_session_id, seq)` was already committed with a different `batch_id`. Inspect `GET /api/race/{race_uid}/telemetry/sync` or fix client sequence tracking.
- `422 VALIDATION_ERROR`: Payload failed schema validation (invalid coordinates, BPM out of `0..300`, batch too large, blank `client_session_id`, etc.). Do not retry the malformed payload unchanged.
- `429 RATE_LIMIT_EXCEEDED`: Respect the `Retry-After` response header before retrying.

When `DEBUG=true` or `ENABLE_DOCS=true` is set on the server, full interactive API schemas are available at `/docs` and `/openapi.json`.
