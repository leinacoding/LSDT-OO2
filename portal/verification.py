from django.core.cache import cache


CODE_ATTEMPT_LIMIT = 5
CODE_ATTEMPT_WINDOW_SECONDS = 600


def code_attempt_key(kind, user_id, record_id):
    return f'protected-code-attempts:{kind}:{user_id}:{record_id}'


def code_attempts_exceeded(key):
    return cache.get(key, 0) >= CODE_ATTEMPT_LIMIT


def record_failed_code_attempt(key):
    cache.add(key, 0, timeout=CODE_ATTEMPT_WINDOW_SECONDS)
    cache.incr(key)


def clear_code_attempts(key):
    cache.delete(key)
