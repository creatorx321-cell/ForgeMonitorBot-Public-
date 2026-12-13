"""A bounded Minecraft Java status query, independent of RCON and local JVMs."""

import asyncio
from dataclasses import dataclass
import json
import struct
import time

import psutil


@dataclass(frozen=True)
class ServerStatus:
    online: bool
    players: int = 0
    capacity: int = 0
    version: str = ""
    latency_ms: int = 0
    names: tuple[str, ...] = ()
    error: str = ""


def system_stats() -> tuple[float, float]:
    return psutil.cpu_percent(interval=0.15), psutil.virtual_memory().percent


def _encode(value: int) -> bytes:
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


async def _number(stream):
    value = 0
    for shift in range(0, 35, 7):
        byte = (await stream.readexactly(1))[0]
        value |= (byte & 127) << shift
        if byte < 128:
            return value
    raise ValueError


async def _query(host: str, port: int) -> ServerStatus:
    address = host.encode("utf-8")
    if len(address) > 255:
        raise ValueError
    reader, writer = await asyncio.open_connection(host, port)
    try:
        handshake = b"\x00" + _encode(47) + _encode(len(address)) + address + struct.pack(">HB", port, 1)
        start = time.perf_counter()
        writer.write(_encode(len(handshake)) + handshake + b"\x01\x00")
        await writer.drain()
        length = await _number(reader)
        if not 3 <= length <= 2**20 or await _number(reader) != 0:
            raise ValueError
        size = await _number(reader)
        if size + len(_encode(size)) + 1 != length:
            raise ValueError
        body = await reader.readexactly(size)
        elapsed = time.perf_counter() - start
        data = json.loads(body.decode("utf-8"))
        version = data["version"]["name"]
        players = data.get("players") or {}
        online, capacity = players.get("online", 0), players.get("max", 0)
        if not isinstance(version, str) or type(online) is not int or type(capacity) is not int:
            raise ValueError
        names = tuple(p["name"][:64] for p in (players.get("sample") or [])[:20]
                      if isinstance(p, dict) and isinstance(p.get("name"), str))
        # Some proxies close after sending the status. Keep the measured round trip in that case.
        ping = b"\x09\x01" + struct.pack(">Q", time.monotonic_ns())
        try:
            start = time.perf_counter()
            writer.write(ping)
            await writer.drain()
            if await asyncio.wait_for(reader.readexactly(10), .65) == ping:
                elapsed = time.perf_counter() - start
        except (asyncio.IncompleteReadError, OSError):
            pass
        return ServerStatus(True, online, capacity, version[:100], round(elapsed * 1000), names)
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass


async def probe(host: str, port: int, timeout: float = 4.0) -> ServerStatus:
    try:
        return await asyncio.wait_for(_query(host, port), timeout)
    except TimeoutError:
        return ServerStatus(False, error="服务器响应超时，请检查游戏端口和 enable-status 配置。")
    except (OSError, asyncio.IncompleteReadError):
        return ServerStatus(False, error="未能连接游戏服务器，请检查服务是否已启动、地址和端口是否正确。")
    except (AttributeError, ValueError, KeyError, TypeError, RecursionError, OverflowError, struct.error):
        return ServerStatus(False, error="未收到有效的 Minecraft Java 版状态，请检查端口。")
