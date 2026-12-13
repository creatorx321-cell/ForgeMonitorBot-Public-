"""Windows desktop configuration and monitoring app."""

import asyncio
import re
import sys
from collections import deque
from datetime import datetime
from pathlib import Path
from threading import Event

from PySide6.QtCore import QThread, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QFrame, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)

from bot import serve
from config import ROOT, Settings, detect_server, load_settings, load_token, save_settings, validate, validate_address
from modules.appearance import STYLE, Overview, Switch, icon
from modules.client import check_discord, explain_error
from modules.discovery import discover
from modules.status import ServerStatus, probe


class Job(QThread):
    """Own the asyncio loop in the worker thread. All widget updates are queued."""

    message = Signal(str)
    snapshot = Signal(object)
    result = Signal(object)
    failed = Signal(str)

    def __init__(self, operation, parent):
        super().__init__(parent)
        self.operation = operation
        self.stopping = Event()
        self.task = None

    async def _run(self):
        self.task = asyncio.current_task()
        if not self.stopping.is_set():
            result = await self.operation(self)
            if result is not None:
                self.result.emit(result)

    def run(self):
        try:
            asyncio.run(self._run())
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            self.failed.emit(explain_error(exc))
        finally:
            self.task = None

    def cancel(self):
        if self.stopping.is_set():
            return
        self.stopping.set()
        task = self.task
        if task:
            try:
                task.get_loop().call_soon_threadsafe(task.cancel)
            except RuntimeError:
                pass  # The worker has already closed its loop.


def label(text, kind=""):
    view = QLabel(text)
    view.setObjectName(kind)
    view.setTextFormat(Qt.TextFormat.PlainText)
    return view


def button(text, action, kind="", symbol=None):
    view = QPushButton(text)
    view.setObjectName(kind)
    view.setCursor(Qt.CursorShape.PointingHandCursor)
    if symbol:
        view.setIcon(icon(symbol))
    view.clicked.connect(action)
    return view


def field(placeholder, limit=250):
    view = QLineEdit()
    view.setPlaceholderText(placeholder)
    view.setMaxLength(limit)
    return view


def row(*items, spacing=10):
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    for item in items:
        if item is None:
            layout.addStretch()
        elif isinstance(item, QVBoxLayout):
            layout.addLayout(item)
        else:
            layout.addWidget(item)
    return layout


def group(caption, editor, optional=False):
    layout = QVBoxLayout()
    layout.setSpacing(6)
    name = label(caption, "label")
    name.setBuddy(editor)
    editor.setAccessibleName(caption)
    if optional:
        layout.addLayout(row(name, label("选填", "muted"), None, spacing=7))
    else:
        layout.addWidget(name)
    layout.addWidget(editor)
    return layout


def channel_id(text: str, caption: str) -> int:
    value = text.strip()
    if not value:
        return 0
    link = re.fullmatch(r"https://(?:www\.)?discord\.com/channels/[0-9]+/([0-9]+)/?", value)
    mention = re.fullmatch(r"<#([0-9]+)>", value)
    if link or mention:
        value = (link or mention)[1]
    if not re.fullmatch("[0-9]{1,20}", value):
        raise ValueError(f"{caption} 无效，请粘贴数字 ID。")
    return int(value)


def number(editor) -> int:
    value = editor.text().strip()
    if not re.fullmatch("[0-9]{1,6}", value):
        raise ValueError(f"{editor.accessibleName()}请填写整数。")
    return int(value)


class Window(QWidget):
    def __init__(self, root: Path = ROOT):
        super().__init__()
        self.root = root
        self.job = None
        self.monitoring = False
        self.closing = False
        self.history = deque(maxlen=250)
        self.last_error = False
        self.setObjectName("body")
        self.setWindowTitle("Forge Monitor  ·  Minecraft 服务器监控")
        self.setWindowIcon(icon("logo", size=64))
        self.resize(994, min(760, self.screen().availableGeometry().height() - 52))
        self.setMinimumSize(820, 500)
        self.setStyleSheet(STYLE)
        main = QVBoxLayout(self)
        main.setContentsMargins(26, 20, 26, 18)
        main.setSpacing(16)
        self.state = label("未启动", "state")
        self.save_button = button("保存设置", self.save, symbol="save")
        self.start_button = button("启动机器人", self.toggle, "action")
        self.start_button.setIcon(icon("play", "white"))
        brand = label("")
        brand.setPixmap(icon("logo", size=40).pixmap(40, 40))
        main.addLayout(row(brand, label("Forge Monitor", "brand"), self.state, None,
                           button("使用帮助", self.help, "quiet", "help"), self.save_button, self.start_button, spacing=12))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content = QWidget()
        scroll.setWidget(self.content)
        main.addWidget(scroll, 1)
        body = QVBoxLayout(self.content)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(16)
        body.addWidget(self.overview())
        self.discord_card = self.discord_form()
        self.game_card = self.game_form()
        cards = row(self.discord_card, self.game_card, spacing=16)
        cards.setStretch(0, 1)
        cards.setStretch(1, 1)
        body.addLayout(cards, 1)
        main.addWidget(self.footer())
        self.window_record = None
        self._load()
        self.start_button.setFocus()

    def overview(self):
        banner = Overview()
        banner.setFixedHeight(106)
        layout = QHBoxLayout(banner)
        layout.setContentsMargins(28, 19, 12, 19)
        layout.setSpacing(8)
        self.metrics = []
        for caption, initial in (("服务器状态", "待检测"), ("在线玩家", "—"), ("响应延迟", "—"), ("游戏版本", "—")):
            block = QVBoxLayout()
            block.setSpacing(5)
            block.addWidget(label(caption, "metric"))
            reading = label(initial, "value")
            reading.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self.metrics.append(reading)
            block.addWidget(reading)
            layout.addLayout(block, 17 if len(self.metrics) < 4 else 22)
        layout.addStretch(27)
        return banner

    def card(self, title, symbol, test):
        box = QFrame()
        box.setObjectName("card")
        contents = QVBoxLayout(box)
        contents.setContentsMargins(21, 18, 21, 18)
        contents.setSpacing(13)
        badge = label("", "symbol")
        badge.setFixedSize(34, 34)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setProperty("green", symbol == "server")
        badge.setPixmap(icon(symbol, "#11876d" if symbol == "server" else "#5053cd", 20).pixmap(20, 20))
        contents.addLayout(row(badge, label(title, "heading"), None, test))
        return box, contents

    def discord_form(self):
        test = button("测试连接", self.test_discord, "link")
        test.setToolTip("检查登录和频道权限，不会发送消息")
        box, layout = self.card("Discord 连接", "chat", test)
        self.token = field("粘贴机器人的 Token", 512)
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.eye = QAction(icon("eye"), "显示或隐藏 Token", self)
        self.eye.setCheckable(True)
        self.eye.toggled.connect(self.show_token)
        self.token.addAction(self.eye, QLineEdit.ActionPosition.TrailingPosition)
        self.status_id = field("粘贴频道 ID 或频道链接")
        self.log_id = field("留空则不推送日志")
        self.guild = field("限制机器人使用的 Discord 服务器")
        layout.addLayout(group("机器人 Token", self.token))
        layout.addLayout(group("状态频道 ID", self.status_id))
        layout.addLayout(group("日志频道 ID", self.log_id, True))
        layout.addLayout(group("Discord 服务器 ID", self.guild, True))
        self.chat = Switch("将玩家聊天转发到日志频道")
        layout.addWidget(self.chat)
        return box

    def game_form(self):
        test = button("测试服务器", self.test_server, "link")
        test.setToolTip("直接查询 Java 版游戏端口，无需 Discord Token")
        box, layout = self.card("Minecraft 服务器", "server", test)
        self.name = field("显示在 Discord 状态卡片上", 100)
        self.directory = field("点击右侧文件夹选择服务端", 1024)
        folder = self.directory.addAction(icon("folder"), QLineEdit.ActionPosition.TrailingPosition)
        folder.setToolTip("浏览文件夹")
        folder.triggered.connect(self.choose_directory)
        self.directory.editingFinished.connect(self.read_directory)
        self.host = field("127.0.0.1", 255)
        self.port = field("25565", 6)
        self.port.setMaximumWidth(122)
        self.interval = field("10 至 3600 秒", 6)
        self.stats = Switch("在状态消息中显示本机 CPU 和内存占用")
        layout.addLayout(group("服务器名称", self.name))
        directory = QVBoxLayout()
        directory.setSpacing(6)
        self.directory.setAccessibleName("服务器目录")
        directory.addWidget(label("服务器目录", "label"))
        directory.addLayout(row(self.directory, button("自动识别", self.autodetect, symbol="detect"), spacing=8))
        layout.addLayout(directory)
        layout.addLayout(row(group("服务器地址", self.host), group("端口", self.port)))
        layout.addLayout(group("状态刷新间隔（秒）", self.interval))
        layout.addWidget(self.stats)
        for editor in (self.host, self.port):
            editor.textChanged.connect(self.reset_metrics)
        return box

    def footer(self):
        box = QFrame()
        box.setObjectName("footer")
        layout = QHBoxLayout(box)
        layout.setContentsMargins(17, 10, 17, 10)
        layout.setSpacing(11)
        symbol = label("")
        symbol.setPixmap(icon("log").pixmap(18, 18))
        self.notice = label("")
        self.notice.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(symbol)
        layout.addWidget(self.notice, 1)
        layout.addWidget(button("运行记录", self.records, "quiet"))
        return box

    def _load(self):
        self.loaded_directory = ""
        try:
            cfg = load_settings(self.root)
            self.token.setText(load_token(self.root))
        except (OSError, ValueError) as exc:
            self.save_button.setEnabled(False)
            self.start_button.setEnabled(False)
            self.error(str(exc) if isinstance(exc, ValueError) else "无法读取配置，请检查本目录的读写权限。")
            return
        self.guild.setText(str(cfg.guild_id or ""))
        self.status_id.setText(str(cfg.status_channel or ""))
        self.log_id.setText(str(cfg.log_channel or ""))
        self.name.setText(cfg.server_name)
        self.directory.setText(cfg.minecraft_path)
        self.loaded_directory = cfg.minecraft_path
        self.host.setText(cfg.host)
        self.port.setText(str(cfg.port))
        self.interval.setText(str(cfg.update_interval))
        self.chat.setChecked(cfg.forward_chat)
        self.stats.setChecked(cfg.show_system)
        if cfg.minecraft_path and not Path(cfg.minecraft_path).is_dir():
            self.error("原服务器目录不存在，请点击文件夹图标重新选择，或用「自动识别」。")
        elif not cfg.status_channel:
            self.report("填入 Token 和状态频道 ID 后即可启动。也可以先测试本地服务器。")
        else:
            self.report("已读取本地设置。启动后会在指定频道更新状态消息。")

    def show_token(self, visible):
        self.token.setEchoMode(QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password)
        self.eye.setIcon(icon("hide" if visible else "eye"))

    def settings(self, discord_only=False):
        directory = self.directory.text().strip().strip('"')
        if directory and not Path(directory).is_absolute():
            directory = str(self.root / directory)
        cfg = Settings(
            guild_id=channel_id(self.guild.text(), "Discord 服务器 ID"),
            status_channel=channel_id(self.status_id.text(), "状态频道 ID"),
            log_channel=channel_id(self.log_id.text(), "日志频道 ID"),
            minecraft_path=directory,
            host="127.0.0.1" if discord_only else self.host.text().strip(),
            port=25565 if discord_only else number(self.port),
            server_name="Minecraft" if discord_only else self.name.text().strip(),
            update_interval=30 if discord_only else number(self.interval),
            show_system=self.stats.isChecked(),
            forward_chat=self.chat.isChecked(),
        )
        token = self.token.text().strip()
        validate(cfg, token, check_path=not discord_only)
        return cfg, token

    def save(self):
        self.eye.setChecked(False)
        try:
            cfg, token = self.settings()
            save_settings(cfg, token, self.root)
        except ValueError as exc:
            self.error(str(exc))
        except OSError:
            self.error("无法保存设置，请检查程序目录的写入权限。")
        else:
            self.report("设置已保存。Token 仅保存在本机 .env 文件中，请勿分享。")
            return cfg, token

    def choose_directory(self):
        path = QFileDialog.getExistingDirectory(self, "选择 Minecraft 服务端目录", self.directory.text() or str(self.root))
        if path:
            self.directory.setText(path)
            self.read_directory(force=True)

    def read_directory(self, force=False):
        directory = self.directory.text().strip().strip('"')
        if not directory:
            self.loaded_directory = ""
            return
        if directory == self.loaded_directory and not force:
            return
        if not Path(directory).is_absolute():
            directory = str(self.root / directory)
        self.directory.setText(directory)
        self.loaded_directory = directory
        try:
            host, port = detect_server(Path(directory))
        except (OSError, ValueError):
            self.error("无法识别 server.properties。请检查服务端目录，或手动填写地址和端口。")
            return
        self.host.setText(host)
        self.port.setText(str(port))
        self.report(f"已识别 {host} 端口 {port}。日志将从所选目录的 logs/latest.log 读取。")

    def autodetect(self):
        directory = self.directory.text().strip()

        async def find(job):
            return await asyncio.to_thread(discover, self.root, directory)

        self.launch("正在查找本地 Java 服务器…", find, self.choose_candidate)

    def choose_candidate(self, candidates):
        if not candidates:
            self.error("未发现本地服务端。请点击文件夹图标，选择包含 server.properties 的目录。")
            return
        directory = str(candidates[0])
        if len(candidates) > 1:
            directory, ok = QInputDialog.getItem(self, "自动识别", "选择要关联的服务器目录", list(map(str, candidates)), 0, False)
            if not ok:
                self.report("已取消自动识别。")
                return
        self.directory.setText(directory)
        self.read_directory(force=True)

    def test_server(self):
        host = self.host.text().strip()
        try:
            port = number(self.port)
            validate_address(host, port)
        except ValueError as exc:
            self.error(str(exc))
            return
        self.launch("正在查询游戏端口…", lambda job: probe(host, port), self.show_test)

    def test_discord(self):
        try:
            cfg, token = self.settings(discord_only=True)
        except ValueError as exc:
            self.error(str(exc))
            return
        self.launch("正在验证 Discord 登录和频道权限…", lambda job: asyncio.wait_for(check_discord(cfg, token), 25), self.report)

    def toggle(self):
        if self.job:
            self.start_button.setEnabled(False)
            self.state.setText("停止中")
            self.job.cancel()
            return
        saved = self.save()
        if saved:
            cfg, token = saved
            self.launch("正在连接 Discord…",
                        lambda job: serve(cfg, token, job.message.emit, job.snapshot.emit, self.root))

    def launch(self, message, operation, receive=None):
        if self.job:
            return
        self.eye.setChecked(False)
        self.report(message)
        self.last_error = False
        self.monitoring = receive is None
        self.was_enabled = self.save_button.isEnabled()
        self.set_active(True)
        self.job = Job(operation, self)
        self.job.message.connect(self.report)
        self.job.snapshot.connect(self.show_status)
        self.job.failed.connect(self.error)
        if receive:
            self.job.result.connect(receive)
        self.job.finished.connect(self.finished)
        self.job.start()

    def set_active(self, active):
        for widget in (self.save_button, self.discord_card, self.game_card):
            widget.setEnabled(not active)
        running = active and self.monitoring
        self.start_button.setEnabled(running or not active)
        self.start_button.setText("停止机器人" if running else "启动机器人")
        self.start_button.setIcon(icon("stop" if running else "play", "white"))
        self.state.setText("连接中" if running else "未启动")
        for widget in (self.state, self.start_button):
            widget.setProperty("active", running)
            widget.style().polish(widget)
        if not active and not self.was_enabled:
            self.start_button.setEnabled(False)
            self.save_button.setEnabled(False)

    @Slot()
    def finished(self):
        self.job.deleteLater()
        self.job = None
        self.set_active(False)
        if self.monitoring:
            self.reset_metrics()
            if not self.last_error:
                self.report("机器人已停止。")
            self.monitoring = False
        if self.closing:
            QTimer.singleShot(0, self.close)

    def reset_metrics(self):
        for view, value in zip(self.metrics, ("待检测", "—", "—", "—")):
            view.setText(value)
            view.setToolTip("")
            view.setStyleSheet("")

    def show_test(self, status):
        self.show_status(status)
        if status.online:
            self.report(f"服务器在线，当前 {status.players}/{status.capacity} 人，延迟 {status.latency_ms} ms。")
        else:
            self.error(status.error or "服务器未响应，请核对游戏端口和 enable-status 设置。")

    @Slot(object)
    def show_status(self, status: ServerStatus):
        if self.monitoring and self.job and not self.job.stopping.is_set():
            self.state.setText("运行中")
        current, players, latency, version = self.metrics
        current.setText("在线" if status.online else "未响应")
        current.setStyleSheet("color:#7de5c7;" if status.online else "color:#ffc499;")
        current.setToolTip(status.error or "")
        players.setText(f"{status.players} / {status.capacity}" if status.online and status.capacity else "—")
        latency.setText(f"{status.latency_ms} ms" if status.online else "—")
        version.setText(version.fontMetrics().elidedText(status.version, Qt.TextElideMode.ElideRight, version.width()) if status.online else "—")
        version.setToolTip(status.version if status.online else "")

    @Slot(str)
    def error(self, message):
        self.last_error = True
        self.report(message, True)

    @Slot(str)
    def report(self, message, error=False):
        stamp = datetime.now().strftime("%H:%M:%S")
        text = f"{stamp}   {message}"
        self.history.append(text)
        self.notice.setStyleSheet("color:#b23049;" if error else "color:#444f6c;")
        self.notice.setText(text)
        self.notice.setToolTip(text)
        if self.window_record:
            self.window_record.appendPlainText(text)

    def records(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("运行记录")
        dialog.resize(700, 410)
        layout = QVBoxLayout(dialog)
        self.window_record = QPlainTextEdit()
        self.window_record.setReadOnly(True)
        self.window_record.setMaximumBlockCount(self.history.maxlen)
        self.window_record.appendPlainText("\n".join(self.history))
        layout.addWidget(self.window_record)
        layout.addLayout(row(label("仅保留本次会话最近 250 条记录", "muted"), None, button("关闭", dialog.accept)))
        dialog.exec()
        self.window_record = None
        dialog.deleteLater()

    def help(self):
        QMessageBox.information(self, "使用帮助", (
            "1. 将机器人邀请到你的 Discord 服务器，授予查看频道、发送消息、嵌入链接和读取历史消息权限。\n\n"
            "2. 在 Discord 的「用户设置 → 高级」开启开发者模式，右键复制频道 ID。填入 Token 和状态频道，日志频道可留空。\n\n"
            "3. 自动识别或选择包含 server.properties 的服务端目录。只查在线状态也可以直接填写 Java 版游戏地址和端口。\n\n"
            "4. 分别测试，再启动机器人。测试不会发消息。停止或关闭本程序不会关闭游戏服务器。\n\n"
            "Token 以明文存放在本机 .env 中。分发模板时只复制程序文件。"
        ))

    def closeEvent(self, event: QCloseEvent):
        if self.job:
            event.ignore()
            self.closing = True
            self.start_button.setEnabled(False)
            self.job.cancel()
        else:
            event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = Window()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
