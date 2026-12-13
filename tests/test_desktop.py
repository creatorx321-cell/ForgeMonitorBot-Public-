import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import AsyncMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QLineEdit

import bot
import desktop
from config import Settings, load_settings, load_token
from modules.discovery import discover
from modules.status import ServerStatus


STATUS_ID = 123456789012345678
LOG_ID = 223456789012345678
TOKEN = "test-only.credential.never-used"


def sample():
    return ServerStatus(online=True, players=3, capacity=20, version="1.21.5",
                        latency_ms=11, names=(), error="")


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        with patch.dict(os.environ, {"DISCORD_TOKEN": ""}):
            self.window = desktop.Window(self.root)
        self.window.setAttribute(desktop.Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.window.show()
        self.app.processEvents()
        self.window.token.setText(TOKEN)
        self.window.status_id.setText(f"https://discord.com/channels/{LOG_ID}/{STATUS_ID}")

    def wait_for(self, condition):
        start = time.monotonic()
        while not condition() and time.monotonic() - start < 5:
            self.app.processEvents()
            time.sleep(.01)
        self.assertTrue(condition(), list(self.window.history))

    def tearDown(self):
        self.window.close()
        self.wait_for(lambda: self.window.job is None)
        self.app.processEvents()

    def test_save_and_reload(self):
        w = self.window
        self.assertEqual(w.token.echoMode(), QLineEdit.EchoMode.Password)
        w.eye.setChecked(True)
        w.name.setText("测试服务器")
        w.save_button.click()
        self.assertEqual(w.token.echoMode(), QLineEdit.EchoMode.Password)
        cfg = load_settings(self.root)
        self.assertEqual(cfg.status_channel, STATUS_ID)
        self.assertEqual(cfg.server_name, "测试服务器")
        self.assertEqual(load_token(self.root), TOKEN)
        self.assertNotIn(TOKEN, "\n".join(w.history))
        self.assertNotIn(TOKEN, (self.root / "config.json").read_text(encoding="utf-8"))

    def test_no_start_invalid_id(self):
        self.window.status_id.setText(f"https://discord.com/channels/1/{STATUS_ID}/9999")
        with patch("desktop.serve") as server:
            self.window.start_button.click()
            server.assert_not_called()
            self.assertTrue(self.window.last_error)
            self.assertFalse((self.root / ".env").exists())

    def test_detect_and_probe_without_token(self):
        w = self.window
        w.token.clear()
        server = self.root / "局域网 服务器"
        server.mkdir()
        (server / "server.properties").write_text("server-ip=\nserver-port=25572\n")
        with patch("desktop.discover", return_value=[server]):
            w.autodetect()
            self.wait_for(lambda: w.job is None)
        self.assertEqual(w.port.text(), "25572")
        with patch("desktop.probe", new=AsyncMock(return_value=sample())) as request:
            w.test_server()
            self.wait_for(lambda: w.job is None)
            request.assert_awaited_once_with("127.0.0.1", 25572)
        self.assertEqual([m.text() for m in w.metrics], ["在线", "3 / 20", "11 ms", "1.21.5"])
        w.port.setText("25565")
        self.assertEqual(w.metrics[0].text(), "待检测")
        self.assertFalse((self.root / "config.json").exists())

    def test_discord_probe_without_local_path(self):
        w = self.window
        w.log_id.setText(f"<#{LOG_ID}>")
        w.port.clear()
        with patch("desktop.check_discord", new=AsyncMock(return_value="验证成功")) as discord:
            w.test_discord()
            self.wait_for(lambda: w.job is None)
            self.assertEqual(discord.await_args.args[0].log_channel, LOG_ID)
        self.assertIn("验证成功", w.notice.text())
        self.assertFalse((self.root / ".env").exists())

    def test_stop_then_restart_and_close(self):
        stops = []

        async def fake_bot(settings, token, report, snapshot, root):
            report("已连接")
            snapshot(sample())
            try:
                await asyncio.Event().wait()
            finally:
                stops.append(True)

        w = self.window
        with patch("desktop.serve", fake_bot):
            for stop in (w.start_button.click, w.close):
                w.start_button.click()
                self.wait_for(lambda: w.state.text() == "运行中")
                self.assertFalse(w.save_button.isEnabled())
                stop()
                self.wait_for(lambda: w.job is None)
                self.assertTrue(w.save_button.isEnabled())
            self.assertEqual(len(stops), 2)


class DiscoveryTests(unittest.TestCase):
    def test_local_and_java_candidates(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "app"
            java = root / "nested" / "game"
            selected = Path(tmp) / "selected"
            other = Path(tmp) / "other"
            for directory in (java, selected, other):
                directory.mkdir(parents=True)
                (directory / "server.properties").touch()
            with patch("modules.discovery._java_directories", return_value=[java, selected]):
                self.assertEqual(discover(root, str(selected)), [selected.resolve(), java.resolve(), other.resolve()])

    def test_same_folder_rejects_two_running_clients(self):
        async def exercise(root):
            settings = Settings(status_channel=STATUS_ID)
            with patch("bot.MonitorClient") as client:
                entered = asyncio.Event()
                release = asyncio.Event()

                async def hold(token):
                    entered.set()
                    await release.wait()

                client.return_value.__aenter__.return_value.start = hold
                args = (settings, TOKEN, print, print, root)
                serving = asyncio.create_task(bot.serve(*args))
                await asyncio.wait_for(entered.wait(), 2)
                with self.assertRaisesRegex(ValueError, "已有机器人"):
                    await bot.serve(*args)
                release.set()
                await serving
                await bot.serve(*args)

        with TemporaryDirectory() as tmp:
            asyncio.run(exercise(Path(tmp)))


if __name__ == "__main__":
    unittest.main()
