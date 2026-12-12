from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from open_workshop_telegram_bot.utils import (
    download_archive_filename,
    extract_filename,
    is_factorio_source_id,
    is_factorio_workshop_url,
    is_open_workshop_url,
    is_steam_workshop_url,
    parse_link,
)


class DownloadFilenameTests(unittest.TestCase):
    def test_prefers_utf8_filename_and_parses_quoted_ascii(self) -> None:
        self.assertEqual(extract_filename('attachment; filename="Example.tar.zst"'), "Example.tar.zst")
        self.assertEqual(
            extract_filename("attachment; filename=\"____.tar.zst\"; filename*=UTF-8''%D0%A2%D0%B5%D1%81%D1%82.tar.zst"),
            "Тест.tar.zst",
        )
        self.assertEqual(extract_filename('attachment; filename="a;b.zip"'), "a;b.zip")
        self.assertEqual(
            extract_filename("attachment; filename=old.zip; filename*=UTF-8''100%25.tar.zst"),
            "100%.tar.zst",
        )

    def test_invalid_or_missing_extended_filename_uses_safe_fallback(self) -> None:
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.assertEqual(
                extract_filename("attachment; filename=good.zip; filename*=UTF-8''%FF"),
                "good.zip",
            )
            self.assertEqual(
                extract_filename("attachment; filename=good.zip; filename*=UTF-8''%ZZ"),
                "good.zip",
            )
            self.assertEqual(
                extract_filename("attachment; filename=good.zip; filename*=unknown-charset''%C3%A9"),
                "good.zip",
            )
            self.assertEqual(extract_filename("attachment; filename="), "")
        self.assertEqual(
            download_archive_filename("", "../Mod.zip", 10, "application/zstd"),
            "Mod.tar.zst",
        )
        self.assertEqual(
            download_archive_filename("", "", 10, "application/zstd"), "10.tar.zst"
        )
        self.assertEqual(
            download_archive_filename('attachment; filename="old.zip"', "", 10, "application/zip"),
            "old.zip",
        )

    def test_filename_cannot_escape_directory_or_contain_controls(self) -> None:
        self.assertEqual(extract_filename('attachment; filename="../dir/file.zip"'), "file.zip")
        self.assertEqual(
            download_archive_filename("", "C:\\mods\\bad\x01name.zip", 10, "application/zip"),
            "bad_name.zip",
        )


class LinkParsingTests(unittest.TestCase):
    def test_detects_steam_workshop_urls(self) -> None:
        self.assertTrue(
            is_steam_workshop_url(
                "https://steamcommunity.com/sharedfiles/filedetails/?id=3701480464"
            )
        )
        self.assertTrue(
            is_steam_workshop_url(
                "https://www.steamcommunity.com/workshop/filedetails/?id=3701480464"
            )
        )

    def test_detects_factorio_urls(self) -> None:
        self.assertTrue(is_factorio_workshop_url("https://mods.factorio.com/mod/Teleportation_Redux"))
        self.assertTrue(
            is_factorio_workshop_url("https://mods.factorio.com/mods/Apriori/Teleportation")
        )
        self.assertFalse(is_open_workshop_url("https://mods.factorio.com/mod/Teleportation_Redux"))

    def test_parse_link_returns_steam_workshop_id(self) -> None:
        self.assertEqual(
            parse_link(
                "https://steamcommunity.com/sharedfiles/filedetails/?id=3701480464"
            ),
            "3701480464",
        )

    def test_parse_link_returns_factorio_mod_id(self) -> None:
        self.assertEqual(
            parse_link("https://mods.factorio.com/mod/Teleportation_Redux"),
            "Teleportation_Redux",
        )
        self.assertEqual(
            parse_link("https://mods.factorio.com/mods/Apriori/Teleportation"),
            "Teleportation",
        )

    def test_factorio_source_id_helper(self) -> None:
        self.assertTrue(is_factorio_source_id("Teleportation_Redux"))
        self.assertTrue(is_factorio_source_id("ribbonia"))
        self.assertFalse(is_factorio_source_id("steam"))

    def test_parse_link_returns_open_workshop_mod_id(self) -> None:
        self.assertEqual(
            parse_link(
                "https://openworkshop.miskler.ru/mod/69752?game=5",
            ),
            "69752",
        )

    def test_parse_link_returns_open_workshop_mod_id_for_any_host(self) -> None:
        self.assertEqual(
            parse_link("https://example.com/mod/69752?game=5"),
            "69752",
        )

    def test_parse_link_returns_open_workshop_api_mod_id(self) -> None:
        self.assertEqual(
            parse_link(
                "https://api.openworkshop.miskler.ru/mods/69752",
            ),
            "69752",
        )

    def test_parse_link_returns_open_workshop_api_query_id(self) -> None:
        self.assertEqual(
            parse_link(
                "https://api.openworkshop.miskler.ru/mods?id=69752",
            ),
            "69752",
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
