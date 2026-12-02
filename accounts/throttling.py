import hashlib

from django.conf import settings
from django.core.cache import cache


def get_client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        first_hop = forwarded.split(",")[0].strip()
        if first_hop:
            return first_hop[:64]
    return (request.META.get("REMOTE_ADDR") or "unknown")[:64]


def _key(prefix, *parts):
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:32]
    return f"bc:rl:{prefix}:{digest}"


def _increment_counter(key, timeout):
    if cache.add(key, 1, timeout=timeout):
        return 1
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=timeout)
        return 1


def is_login_throttled(request, identifier):
    if not getattr(settings, "AUTH_RATE_LIMIT_ENABLED", True):
        return False
    ip = get_client_ip(request)
    ip_max = getattr(settings, "LOGIN_RATE_LIMIT_IP_MAX", 15)
    if (cache.get(_key("login-ip", ip)) or 0) >= ip_max:
        return True
    normalized = (identifier or "").strip().lower()
    if normalized:
        acct_max = getattr(settings, "LOGIN_RATE_LIMIT_ACCOUNT_MAX", 5)
        if (cache.get(_key("login-acct", ip, normalized)) or 0) >= acct_max:
            return True
    return False


def record_failed_login(request, identifier):
    if not getattr(settings, "AUTH_RATE_LIMIT_ENABLED", True):
        return
    ip = get_client_ip(request)
    window = getattr(settings, "LOGIN_RATE_LIMIT_WINDOW_SECONDS", 600)
    _increment_counter(_key("login-ip", ip), window)
    normalized = (identifier or "").strip().lower()
    if normalized:
        _increment_counter(_key("login-acct", ip, normalized), window)


def reset_login_throttle(request, identifier):
    ip = get_client_ip(request)
    normalized = (identifier or "").strip().lower()
    if normalized:
        cache.delete(_key("login-acct", ip, normalized))


def is_registration_throttled(request):
    if not getattr(settings, "AUTH_RATE_LIMIT_ENABLED", True):
        return False
    ip = get_client_ip(request)
    reg_max = getattr(settings, "REGISTER_RATE_LIMIT_IP_MAX", 5)
    return (cache.get(_key("reg-ip", ip)) or 0) >= reg_max


def record_registration_attempt(request):
    if not getattr(settings, "AUTH_RATE_LIMIT_ENABLED", True):
        return
    ip = get_client_ip(request)
    window = getattr(settings, "REGISTER_RATE_LIMIT_WINDOW_SECONDS", 900)
    _increment_counter(_key("reg-ip", ip), window)
