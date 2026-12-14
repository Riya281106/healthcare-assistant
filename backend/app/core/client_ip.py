from fastapi import Request

from app.core.config import settings


def client_ip(request: Request) -> str:
    """
    The address used for rate limits, lockouts and the audit log.

    Behind a reverse proxy the socket address is the proxy's, so every user would
    share one bucket. With TRUSTED_PROXY_COUNT=N the Nth entry from the END of
    X-Forwarded-For is used (the entry written by the proxy closest to you), which
    a client cannot forge by sending its own header. With 0 the header is ignored.
    """

    count = settings.TRUSTED_PROXY_COUNT

    if count > 0:
        forwarded = request.headers.get("x-forwarded-for", "")
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if len(parts) >= count:
            return parts[-count]

    return request.client.host if request.client else "unknown"
