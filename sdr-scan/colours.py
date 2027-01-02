"""Makes the signals in a heat map stand out. Only the colour table of the picture changes, so it is quick, and the stored map stays as it is."""
import re
import struct
import zlib
from urllib.parse import parse_qsl

HIDE, CONTRAST = range(0, 81), range(1, 11)     # the sliders on the page: percent of the colour scale, and times

def wanted(query: str) -> tuple[int, int]:
    """What the sliders say: how much of the weak side turns dark, and the contrast of the rest."""
    q = dict(parse_qsl(query))
    hide, contrast = q.get('hide', '0'), q.get('contrast', '1')
    if not re.fullmatch('[0-9]{1,2}', hide) or not re.fullmatch('[0-9]{1,2}', contrast) or int(hide) not in HIDE or int(contrast) not in CONTRAST:
        raise ValueError('Choose 0 to %d for what to hide, and 1 to %d for the contrast.' % (HIDE[-1], CONTRAST[-1]))
    return int(hide), int(contrast)

def stand_out(png: bytes, hide: int, contrast: int) -> bytes:
    """The picture with the weakest part of the scale dark, and the rest spread over all colours."""
    at = 8
    while (hide, contrast) != (0, 1) and at + 12 <= len(png):
        size, kind = struct.unpack('>I4s', png[at:at + 8])
        if kind == b'PLTE':
            old = png[at + 8:at + 8 + size]
            last, floor = size // 3 - 1, hide * (size // 3 - 1) / 100
            new = b''.join(old[3 * i:3 * i + 3] for i in (round(min(max((n - floor) / (last - floor) * contrast, 0), 1) * last) for n in range(last + 1)))
            return png[:at + 8] + new + struct.pack('>I', zlib.crc32(kind + new)) + png[at + 12 + size:]
        at += 12 + size
    return png
