"""Read only new, recognized Minecraft events. Do not export raw log lines."""

from collections import Counter
import os
from pathlib import Path
import re


_LINE = re.compile(r"^\[[^]]+\]\s+\[([^]]+)/(INFO|WARN|ERROR|FATAL)\](?:\s+\[[^]]+\])?:\s*(.*)$")
_PLAYER = re.compile(r"([a-zA-Z0-9_]{1,16}) (joined|left) the game")
_ADVANCE = re.compile(r"([a-zA-Z0-9_]{1,16}) has (?:made the advancement|completed the challenge|reached the goal) \[(.{1,150})\]")
_CHAT = re.compile(r"(?:\[Not Secure\] )?<([a-zA-Z0-9_]{1,16})> (.+)")


class LogTail:
    def __init__(self, path: Path, forward_chat: bool = False):
        self.path = path
        self.forward_chat = forward_chat
        self._first = True
        self._identity = None
        self._offset = 0
        self._anchor = b""

    def _read(self) -> list[bytes]:
        first, self._first = self._first, False
        try:
            file = self.path.open("rb")
        except FileNotFoundError:
            self._identity = None
            return []
        with file:
            stat = os.fstat(file.fileno())
            identity = stat.st_dev, stat.st_ino
            if first:
                self._offset = stat.st_size
            elif self._identity != identity or stat.st_size < self._offset:
                self._offset = 0
            elif self._anchor:
                file.seek(self._offset - len(self._anchor))
                if file.read(len(self._anchor)) != self._anchor:
                    self._offset = 0
            self._identity = identity
            # Skip an oversized backlog, starting at a complete line.
            start = max(self._offset, stat.st_size - 65536)
            file.seek(start)
            chunk = file.read(65536)
            end = chunk.rfind(b"\n") + 1
            if start > self._offset:
                chunk = chunk.partition(b"\n")[2] if end else b""
                self._offset = start + end
                lines = chunk[:chunk.rfind(b"\n") + 1].splitlines()
            else:
                self._offset = start + end
                lines = chunk[:end].splitlines()
            size = min(self._offset, 64)
            file.seek(self._offset - size)
            self._anchor = file.read(size)
            return lines

    def read_events(self) -> list[str]:
        events = []
        counts = Counter()
        for raw in self._read():
            match = _LINE.fullmatch(raw.decode("utf-8", "replace"))
            if not match:
                continue
            thread, level, message = match.groups()
            if level != "INFO":
                counts["警告" if level == "WARN" else "错误"] += 1
            elif thread == "Server thread" and message.startswith("Done (") and ")!" in message:
                events.append("🟢 服务器已启动")
            elif thread == "Server thread" and message == "Stopping server":
                events.append("🔴 服务器正在关闭")
            elif player := _PLAYER.fullmatch(message):
                action = "加入了" if player[2] == "joined" else "离开了"
                events.append(f"{player[1]} {action}游戏")
            elif achievement := _ADVANCE.fullmatch(message):
                events.append(f"🏆 {achievement[1]} 达成进度「{achievement[2]}」")
            elif self.forward_chat and (chat := _CHAT.fullmatch(message)):
                events.append(f"💬 {chat[1]} 说「{chat[2][:300]}」")
        if len(events) > 20:
            events = [f"已略过 {len(events) - 20} 条较早的事件"] + events[-20:]
        for what, count in counts.items():
            events.append(f"⚠️ 检测到 {count} 条{what}，详情请查看本机服务端日志。")
        return events
