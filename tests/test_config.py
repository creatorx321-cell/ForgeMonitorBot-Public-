from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch
import os

from config import Settings, detect_server, load_settings, load_token, save_settings, validate


class ConfigTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "config.json"
        self.env = self.root / ".env"
        self.props = self.root / "server.properties"
        self.cfg = Settings(status_channel=123456789012345678)

    def test_existing_config(self):
        self.data.write_text('{"minecraft_path": ".", "guild_id": "123456789012345678", "unrelated": 1}')
        self.props.write_text("server-ip=0.0.0.0\nserver-port=25570\nrcon.password=test")
        self.env.write_text("DISCORD_TOKEN=old\nUNRELATED=keep\n", encoding="utf-8-sig")
        cfg = load_settings(self.root)
        self.assertEqual((cfg.host, cfg.port), ("127.0.0.1", 25570))
        self.assertEqual(cfg.guild_id, self.cfg.status_channel)
        save_settings(self.cfg, "new.token", self.root)
        self.assertEqual(load_token(self.root), "new.token")
        self.assertIn("UNRELATED=keep", self.env.read_text(encoding="utf-8-sig"))
        self.assertEqual(json.loads(self.data.read_text())["unrelated"], 1)
        self.assertNotIn("new.token", self.data.read_text())

    def test_ipv6_and_bad_port(self):
        self.props.write_text("server-ip=\\:\\:1\nserver-port=25601")
        self.assertEqual(detect_server(self.root), ("::1", 25601))
        self.props.write_text("server-port=65536")
        with self.assertRaises(ValueError):
            detect_server(self.root)

    def test_corrupt_file_not_overwritten(self):
        self.data.write_text("broken")
        with self.assertRaises(ValueError):
            save_settings(self.cfg, "new.token", self.root)
        self.assertEqual(self.data.read_text(), "broken")
        self.assertFalse(self.env.exists())

    def test_environment_fallback(self):
        with patch.dict(os.environ, {"DISCORD_TOKEN": "environment"}):
            self.assertEqual(load_token(self.root), "environment")
            save_settings(self.cfg, "local", self.root)
            self.assertEqual(load_token(self.root), "local")

    def test_validation(self):
        for token in ("", "Bot example", "a\nB=xx"):
            with self.assertRaises(ValueError):
                validate(self.cfg, token)
        for opts in ({"port": 0}, {"host": "http://example.com"}, {"update_interval": 1},
                     {"log_channel": 1}, {"log_channel": self.cfg.status_channel}):
            with self.assertRaises(ValueError):
                validate(Settings(status_channel=self.cfg.status_channel, **opts), "test")
