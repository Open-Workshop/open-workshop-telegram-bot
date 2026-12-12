from __future__ import annotations

from aiohttp import ClientResponse


class ArchiveTooLarge(Exception):
    def __init__(self, observed_bytes: int) -> None:
        super().__init__("Archive exceeds attachment limit")
        self.observed_bytes = observed_bytes


async def read_bounded(response: ClientResponse, limit: int, *, truncate: bool = False) -> bytes:
    """Read at most limit bytes; optionally retain only an error-body preview."""
    if limit <= 0:
        raise ValueError("download limit must be positive")
    data = bytearray()
    async for chunk in response.content.iter_chunked(64 * 1024):
        remaining = limit - len(data)
        if len(chunk) > remaining:
            if truncate:
                data.extend(chunk[:remaining])
                return bytes(data)
            raise ArchiveTooLarge(len(data) + len(chunk))
        data.extend(chunk)
    return bytes(data)
