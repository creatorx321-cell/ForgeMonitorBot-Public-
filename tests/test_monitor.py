import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from modules.logs import LogTail
from modules.status import _encode, _number, probe


class ProbeTests(unittest.IsolatedAsyncioTestCase):
    async def query(self, payload, ping=True, timeout=1):
        async def handler(reader, writer):
            try:
                await reader.readexactly(await _number(reader))
                await reader.readexactly(2)
                if payload is None:
                    await reader.read()
                    return
                writer.write(payload)
                await writer.drain()
                if ping:
                    writer.write(await reader.readexactly(10))
                    await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        async with await asyncio.start_server(handler, "127.0.0.1", 0) as server:
            return await probe("127.0.0.1", server.sockets[0].getsockname()[1], timeout)

    async def test_forge_and_proxy(self):
        body = json.dumps({"version": {"name": "Forge 1.21"}, "players": {
            "online": 7, "max": 20, "sample": [{"name": "Alex"}]}, "forgeData": {"mods": ["a"] * 100}
        }).encode()
        data = b"\x00" + _encode(len(body)) + body
        for ping in (True, False):
            result = await self.query(_encode(len(data)) + data, ping)
            self.assertTrue(result.online, result)
            self.assertEqual((result.players, result.capacity, result.version), (7, 20, "Forge 1.21"))
            self.assertEqual(result.names, ("Alex",))
            self.assertGreaterEqual(result.latency_ms, 0)

    async def test_malformed_and_timeout(self):
        for data in (b"\x04\x00\x02{}", b"\xff\xff\xff\xff\xff", _encode(2**22)):
            self.assertFalse((await self.query(data, False)).online)
        self.assertFalse((await self.query(None, False, 0.15)).online)


class LogTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "latest.log"
        self.tail = LogTail(self.path)
        self.prefix = "[16:25:12] [Server thread/INFO] [minecraft/MinecraftServer]: "

    def append(self, message):
        with self.path.open("a", encoding="utf-8") as f:
            f.write(self.prefix + message + "\n")

    def test_missing_then_appears_and_rotates(self):
        self.assertEqual(self.tail.read_events(), [])
        self.append('Done (1.623s)! For help, type "help"')
        self.assertIn("已启动", self.tail.read_events()[0])
        self.path.rename(self.path.with_suffix(".old"))
        self.append("Steve joined the game")
        self.assertIn("Steve", self.tail.read_events()[0])
        self.path.write_text(self.prefix + "Steve left the game\n", encoding="utf-8")
        self.assertIn("离开", self.tail.read_events()[0])
        self.path.write_text(self.prefix + "Alex has made the advancement [新进度]\n", encoding="utf-8")
        self.assertIn("新进度", self.tail.read_events()[0])
        self.assertEqual(self.tail.read_events(), [])

    def test_partial_line_and_filtering(self):
        self.append("Steve joined the game")
        self.assertEqual(self.tail.read_events(), [])
        chat = LogTail(self.path, forward_chat=True)
        chat.read_events()
        self.append("<Steve> private Stopping server")
        with self.path.open("a", encoding="utf-8") as f:
            f.write("[12:59:21] [Server thread/ERROR]: private details\n" + self.prefix + "Alex joined")
        self.assertNotIn("private", "".join(self.tail.read_events()))
        self.assertIn("private Stopping", chat.read_events()[0])
        with self.path.open("a", encoding="utf-8") as f:
            f.write(" the game\n")
        self.assertIn("Alex", self.tail.read_events()[0])

    def test_flood_is_bounded(self):
        self.tail.read_events()
        for _ in range(50):
            self.append("Steve joined the game")
        self.assertLessEqual(len(self.tail.read_events()), 21)
