import re
import unicodedata

DEFAULT_RACE_SLUG = "race"
MAX_RACE_SLUG_BASE_LENGTH = 80


def slugify_race_name(name: str, max_length: int = MAX_RACE_SLUG_BASE_LENGTH) -> str:
    """Convert a race name into a lowercase, URL-safe ASCII slug."""
    ascii_name = (
        unicodedata.normalize("NFKD", name)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")
    if max_length > 0 and len(slug) > max_length:
        slug = slug[:max_length].rstrip("-")
    return slug or DEFAULT_RACE_SLUG


def pick_unique_slug(base_slug: str, existing_slugs: set[str]) -> str:
    """Return base_slug if unused, otherwise append -2, -3, ... until unique."""
    if base_slug not in existing_slugs:
        return base_slug
    suffix = 2
    while True:
        candidate = f"{base_slug}-{suffix}"
        if candidate not in existing_slugs:
            return candidate
        suffix += 1
