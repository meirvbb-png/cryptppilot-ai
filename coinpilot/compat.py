"""Host compatibility guard. The managed host injects FastAPI's native OpenTelemetry hooks; with
opentelemetry-api 1.46 `_logs.get_logger` no longer accepts the positional call FastAPI makes, so every
request failed with 500. Wrap it: same call when it works, a no-op logger when the signature clashes.
Harmless when opentelemetry is absent or compatible."""


def guard_otel():
    try:
        from opentelemetry import _logs
    except Exception:
        return False
    orig = _logs.get_logger
    if getattr(orig, "_cp_guard", False):
        return True

    def get_logger(*a, **k):
        try:
            return orig(*a, **k)
        except TypeError:
            try:
                return orig(a[0] if a else k.get("name", "fastapi"))
            except Exception:
                return _logs.NoOpLogger(a[0] if a else "fastapi")

    get_logger._cp_guard = True
    _logs.get_logger = get_logger
    return True
