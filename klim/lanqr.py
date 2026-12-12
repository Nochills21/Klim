"""A QR code for the phone console, so nobody has to type an address into a phone.

Typing is where onboarding used to fail: Safari turns a bare `192.168.1.141:8710` into
`http://`, and the console only answers HTTPS, so the phone reports "could not connect
to the server". A scan carries the scheme, the address and the port exactly, straight
from the console to the phone camera.

The code carries the URL only. The PIN stays off it on purpose: a URL travels through
browser history, screenshots and clipboard managers, which is the reason the console
stopped accepting `?pin=` in the first place.
"""
from __future__ import annotations

import io

import segno

ERROR_LEVEL = "m"       # a phone camera at an angle needs better than the bare minimum
SCALE = 8               # pixels per module: 1:1 on screen, so the code stays crisp


def png(url: str, scale: int = SCALE, border: int = 4) -> bytes:
    """The URL as a PNG QR code."""
    url = str(url).strip()
    if not url:
        raise ValueError("no address to encode")
    buffer = io.BytesIO()
    segno.make(url, error=ERROR_LEVEL, micro=False).save(buffer, kind="png",
                                                         scale=scale, border=border)
    return buffer.getvalue()


def url_for(host: str, port: int) -> str:
    """The address to encode - always with its scheme, never with a PIN on it."""
    return "https://%s:%d/" % (host, int(port))
