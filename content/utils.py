from django.core.cache import cache


def throttled(request, key, limit, seconds):
    """True when this visitor (by IP) has already done `key` more than `limit` times within `seconds`."""
    k = f"throttle:{key}:{request.META.get('REMOTE_ADDR', '')}"
    n = cache.get(k, 0)
    if n >= limit:
        return True
    cache.set(k, n + 1, seconds)
    return False
