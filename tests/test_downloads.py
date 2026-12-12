from __future__ import annotations

import asyncio
import pathlib
import sys
import unittest

from aiohttp import ClientSession, web

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from open_workshop_telegram_bot.downloads import ArchiveTooLarge, read_bounded


class DownloadStreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_chunked_stream_is_cut_off_and_error_preview_is_bounded(self):
        app = web.Application()
        disconnects = asyncio.Queue()

        async def handler(request):
            response = web.StreamResponse(status=int(request.match_info["status"]))
            await response.prepare(request)
            try:
                for _ in range(100):
                    await response.write(b"x" * 1024)
                    await asyncio.sleep(0.001)
            except ConnectionResetError:
                await disconnects.put(True)
            return response

        app.router.add_get("/{status}", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
        try:
            async with ClientSession() as session:
                async with session.get(base + "/200") as response:
                    with self.assertRaises(ArchiveTooLarge):
                        await read_bounded(response, 2048)
                await asyncio.wait_for(disconnects.get(), 2)
                async with session.get(base + "/503") as response:
                    data = await read_bounded(response, 2048, truncate=True)
                    self.assertEqual(len(data), 2048)
                await asyncio.wait_for(disconnects.get(), 2)
        finally:
            await runner.cleanup()
