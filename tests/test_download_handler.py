from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp import web

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

try:
    import telebot  # noqa: F401
except ImportError:
    HAS_TELEBOT = False
else:
    HAS_TELEBOT = True

if HAS_TELEBOT:
    from open_workshop_telegram_bot import app as bot_app


class FakeBot:
    def __init__(self):
        self.handlers = []
        self.reply_to = AsyncMock()
        self.send_message = AsyncMock()
        self.send_document = AsyncMock()

    def message_handler(self, **kwargs):
        def register(func):
            self.handlers.append((kwargs, func))
            return func
        return register


@unittest.skipUnless(HAS_TELEBOT, "install pyTelegramBotAPI to exercise message handlers")
class DownloadHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.archive_size = 3
        self.direct_size = None
        self.archive_calls = 0
        self.status = 200
        self.server = web.Application()
        self.server.router.add_get("/mods/{mod_id}", self.mod_info)
        self.server.router.add_post("/mods/{mod_id}/download-url", self.download_url)
        self.server.router.add_get("/archive", self.archive)
        self.runner = web.AppRunner(self.server)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", 0)
        await site.start()
        self.base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
        config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        config["server"]["api_address"] = self.base
        config["download"]["large_file_threshold_bytes"] = 8
        config["download"]["telegram_file_max_bytes"] = 8
        config["download"]["max_concurrent_downloads"] = 1
        self.config = config
        self.bot = FakeBot()
        self.stats_patch = patch.object(bot_app.bot_stats, "record_counts")
        self.stats_patch.start()
        bot_app.register_handlers(self.bot, config)
        self.handler = next(func for kwargs, func in self.bot.handlers if "func" in kwargs)
        self.message = SimpleNamespace(text="1", id=100, chat=SimpleNamespace(id=1))

    async def asyncTearDown(self):
        self.stats_patch.stop()
        await self.runner.cleanup()

    async def mod_info(self, request):
        self.assertEqual(request.query.get("include"), "builds")
        return web.json_response({"id": 1, "name": "mod", "builds": [{"id":42, "size_direct": self.direct_size}]})

    async def download_url(self, request):
        self.assertEqual(request.query.get("build_id"), "42")
        return web.json_response({"download_url": self.base + "/archive"})

    async def archive(self, request):
        self.archive_calls += 1
        response = web.StreamResponse(status=self.status, headers={"Content-Type": "application/zstd", "Content-Disposition": 'attachment; filename="mod.tar.zst"'})
        await response.prepare(request)
        try:
            await response.write(b"z" * self.archive_size)
        except ConnectionResetError:
            pass
        return response

    async def test_known_direct_size_skips_archive_download(self):
        self.direct_size = 20
        await self.handler(self.message)
        self.assertEqual(self.archive_calls, 0)
        self.bot.send_document.assert_not_awaited()
        self.bot.send_message.assert_awaited_once()

    async def test_unknown_size_is_bounded_and_large_file_gets_direct_link(self):
        self.archive_size = 20
        await self.handler(self.message)
        self.bot.send_document.assert_not_awaited()
        self.bot.send_message.assert_awaited_once()
        self.assertIn("слишком большой", self.bot.send_message.await_args.args[1])

    async def test_503_does_not_send_a_file(self):
        self.status = 503
        self.archive_size = 70_000
        await self.handler(self.message)
        self.bot.send_document.assert_not_awaited()
        self.bot.reply_to.assert_awaited()

    async def test_telegram_limit_wins_over_the_configured_large_file_threshold(self):
        self.config["download"]["telegram_file_max_bytes"] = 4
        bot = FakeBot()
        bot_app.register_handlers(bot, self.config)
        handler = next(func for kwargs, func in bot.handlers if "func" in kwargs)
        self.archive_size = 5
        await handler(self.message)
        bot.send_document.assert_not_awaited()
        bot.send_message.assert_awaited_once()

    async def test_slot_stays_held_until_telegram_finishes_sending(self):
        sending = asyncio.Event()
        release = asyncio.Event()

        async def send_document(*_args, **kwargs):
            self.assertEqual(kwargs["visible_file_name"], "mod.tar.zst")
            self.assertEqual(kwargs["document"].read(), b"zzz")
            sending.set()
            await release.wait()

        self.bot.send_document.side_effect = send_document
        first = asyncio.create_task(self.handler(self.message))
        await asyncio.wait_for(sending.wait(), 2)
        second = asyncio.create_task(self.handler(self.message))
        await asyncio.sleep(0.05)
        self.assertEqual(self.archive_calls, 1)
        release.set()
        await asyncio.wait_for(asyncio.gather(first, second), 2)
        self.assertEqual(self.archive_calls, 2)

    async def test_cancelled_send_releases_slot(self):
        sending = asyncio.Event()

        async def blocked_send(*_args, **_kwargs):
            sending.set()
            await asyncio.Event().wait()

        self.bot.send_document.side_effect = blocked_send
        task = asyncio.create_task(self.handler(self.message))
        await asyncio.wait_for(sending.wait(), 2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.bot.send_document.side_effect = None
        await asyncio.wait_for(self.handler(self.message), 2)
        self.assertEqual(self.archive_calls, 2)
