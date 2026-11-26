import socket
import ipaddress
from urllib.parse import urlparse
from fastapi import status

from app.core.exceptions import PulsePayException

def validate_webhook_url(url: str) -> str:
    parsed = urlparse(url)
    
    if parsed.scheme != "https" or not parsed.hostname:
        raise PulsePayException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, 
            title="Invalid Webook URL", 
            detail="Invalid Webook URL", 
            error_type="https://pulsepay.hu/errors/ssrf-blocked"
        )
        
    hostname = parsed.hostname.lower().rstrip(".")
    
    if hostname == "localhost" or hostname.endswith(".local"):
        raise PulsePayException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, 
            title="Blocked Webook URL", 
            detail="Localhost and .local domains are not allowed", 
            error_type="https://pulsepay.hu/errors/ssrf-blocked"
        )
        
    try:        
        addr_info = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise PulsePayException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, 
            title="Unresolvable Webhook Host", 
            detail="Could not resolve webhook hostname.", 
            error_type="https://pulsepay.hu/errors/ssrf-blocked"
        )
        
    for entry in addr_info:
        ip_str = entry[4][0]
        ip = ipaddress.ip_address(ip_str)
        
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified):
            raise PulsePayException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                title="SSRF Protection Violation",
                detail="Webhook URL resolves to a restricted internal or private IP address.",
                error_type="https://pulsepay.hu/errors/ssrf-blocked"
            )
            
    return url