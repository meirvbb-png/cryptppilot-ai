"""Optional Sentry. No-op when SENTRY_DSN is unset or sentry-sdk is not installed."""
import logging, os

log = logging.getLogger("cp2")


def init():
    dsn = os.environ.get("SENTRY_DSN", "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:
        log.warning("SENTRY_DSN is set but sentry-sdk is not installed")
        return False
    sentry_sdk.init(dsn=dsn, traces_sample_rate=0.0, send_default_pii=False)
    return True


def capture(exc):
    if not os.environ.get("SENTRY_DSN", "").strip():
        return
    try:
        import sentry_sdk
        sentry_sdk.capture_exception(exc)
    except Exception:
        log.warning("sentry capture failed", exc_info=True)
