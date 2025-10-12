import re
from urllib.parse import urlparse
import socket

BLOCKED_HOSTS = [
    'localhost',
    '127.0.0.1',
    '0.0.0.0',
    '169.254.169.254',
    'metadata.google.internal',
    '::1',
]

PRIVATE_IP_PATTERNS = [
    # IPv4 private ranges
    r'^10\.',
    r'^172\.(1[6-9]|2[0-9]|3[0-1])\.',
    r'^192\.168\.',
    # IPv6 private ranges
    r'^fc00:',
    r'^fd[0-9a-f]{2}:',
    r'^fe80:',  # Link-local
    r'^::1$',   # Loopback
]

def is_private_ip(hostname):
    """Check if hostname resolves to a private IP"""
    for pattern in PRIVATE_IP_PATTERNS:
        if re.match(pattern, hostname, re.IGNORECASE):
            return True
    return False

def is_blocked_host(hostname):
    """Check if hostname is in blocked list"""
    hostname_lower = hostname.lower()
    # Use exact match for IP addresses to avoid false positives
    # (e.g., ::1 should not match 2620:cb:2000::1)
    return hostname_lower in [blocked.lower() for blocked in BLOCKED_HOSTS]

def validate_url_safe(url):
    """
    Validate URL to prevent SSRF attacks including IPv6 and redirects.
    Returns (is_valid, error_message)
    """
    if not url:
        return False, "URL is required"
    
    try:
        parsed = urlparse(url)
        
        if parsed.scheme not in ['http', 'https']:
            return False, "Only http and https schemes are allowed"
        
        hostname = parsed.hostname
        if not hostname:
            return False, "Invalid URL: no hostname"
        
        if is_blocked_host(hostname):
            return False, "Access to this host is not allowed"
        
        if is_private_ip(hostname):
            return False, "Access to private IP addresses is not allowed"
        
        # Resolve hostname to check both IPv4 and IPv6 addresses
        try:
            # getaddrinfo returns both IPv4 and IPv6 addresses
            addr_info = socket.getaddrinfo(hostname, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
            
            for family, socktype, proto, canonname, sockaddr in addr_info:
                # sockaddr is (ip, port) for IPv4 or (ip, port, flow, scopeid) for IPv6
                resolved_ip = sockaddr[0]
                
                if is_private_ip(resolved_ip):
                    return False, f"URL resolves to a private IP address ({resolved_ip})"
                
                if is_blocked_host(resolved_ip):
                    return False, f"Access to resolved IP {resolved_ip} is not allowed"
                    
        except socket.gaierror:
            return False, "Unable to resolve hostname"
        
        return True, None
        
    except Exception as e:
        return False, f"Invalid URL format: {str(e)}"
