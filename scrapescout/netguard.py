"""Keep links found in scraped data away from this computer and its local network.

A stranger controls their own bio and website field, so those links must not reach addresses like
127.0.0.1 or 192.168.x.x. The name is checked just before the request; a DNS server that changes
its answer in between could still slip through, so this is a guard and not a sandbox.
"""

import ipaddress
import socket
from urllib.parse import urlparse


class PrivateAddress(ValueError):
    """The link does not lead to the public internet."""


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split('%')[0])
    ip = getattr(ip, 'ipv4_mapped', None) or ip
    return ip.is_global and not ip.is_multicast


def require_public(url: str) -> None:
    """Raise PrivateAddress unless every address behind the URL's host is on the public internet."""
    try:
        parsed = urlparse(url)
        host = parsed.hostname
        if parsed.scheme not in ('http', 'https') or not host:
            raise PrivateAddress(f'not a web address: {url[:100]}')
        found = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
        public = bool(found) and all(_is_public(info[4][0]) for info in found)
    except PrivateAddress:
        raise
    except (OSError, ValueError) as exc:
        raise PrivateAddress(f'cannot resolve {url[:100]}: {exc}') from exc
    if not public:
        raise PrivateAddress(f'{host} is not a public address')
