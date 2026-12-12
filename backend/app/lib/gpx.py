import gpxpy


def is_gpx_filename(filename: str | None) -> bool:
    """Return True if the uploaded filename has a case-insensitive .gpx extension."""
    return bool(filename and filename.lower().endswith(".gpx"))


def extract_route_from_gpx(gpx_bytes: bytes, max_points: int) -> list[dict[str, float]]:
    """
    Parse GPX XML bytes synchronously (intended for threadpool execution),
    rejecting dangerous XML declarations and bounding total extracted points.
    """
    header_sample = gpx_bytes[:4096].lower()
    if b"<!doctype" in header_sample or b"<!entity" in header_sample:
        raise ValueError("XML DOCTYPE and ENTITY declarations are not permitted.")

    gpx = gpxpy.parse(gpx_bytes)
    route = [
        {"latitude": float(point.latitude), "longitude": float(point.longitude)}
        for track in gpx.tracks
        for segment in track.segments
        for point in segment.points
    ]
    if not route:
        raise ValueError("GPX file contains no track points.")
    if len(route) > max_points:
        raise ValueError(f"GPX file exceeds the maximum allowed {max_points} track points.")
    return route
