from fastapi import Request
from slowapi import Limiter
from slowapi.util import get_remote_address
from app.utils.security_alerts import get_real_client_ip


def get_rate_limit_key(request: Request) -> str:
    """
    Identify clients by their real public IP behind Cloudflare and Docker NGINX,
    instead of request.client.host (which is always the NGINX container IP and
    would force every visitor worldwide to share a single rate-limit bucket).
    """
    return get_real_client_ip(request) or get_remote_address(request)


limiter = Limiter(key_func=get_rate_limit_key)

