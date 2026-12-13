# Forge Monitor

用中文桌面界面把一台 Minecraft Java 版服务器接到 Discord。支持 Forge 和使用标准 Java 状态协议的服务端。每个目录独立保存设置，适合复制给其他服主。

## 第一次使用

1. 将 Windows 版压缩包解压到有写入权限的目录，双击 `ForgeMonitor.exe`。单文件版已包含 Python 运行环境。程序启动时会加载同目录的配置，点击「启动机器人」后才会发消息。
2. 准备 Discord 应用的机器人 Token。将机器人邀请到你的 Discord 服务器，给它目标文字频道的「查看频道」「发送消息」「嵌入链接」权限。状态频道还需要「读取历史消息」。无需管理员权限。
3. 在 Discord 用户设置的「高级」中打开开发者模式，右键文字频道复制 ID。填写 **机器人 Token** 和 **状态频道 ID**。也可以直接粘贴频道链接。需要转发游戏事件时填写日志频道 ID。两个频道应在同一个 Discord 服务器里。「Discord 服务器 ID」可留空，填写后将限制频道所属的服务器。
4. 点击「自动识别」，或点击目录框右侧的文件夹图标，选择包含 `server.properties` 的服务端目录。程序会读取 `server-ip` 和 `server-port`。也可以直接填写主机和游戏端口，默认 `127.0.0.1` 和 `25565`。使用日志频道时必须指定有效目录。
5. 点击「测试服务器」查询游戏端口。此操作不需要 Token。「测试连接」检查 Discord 登录和频道权限。两个测试都不发消息。
6. 点击「启动机器人」保存并开始监控。只想保存可点「保存设置」。要修改配置，先停止机器人。关闭程序会结束监控，游戏服务器会继续运行。

## 运行方式

- 状态消息按设定间隔更新，默认 30 秒，可设为 10 至 3600 秒。展示在线状态、人数、延迟、游戏版本和检测时间。可选择展示运行本程序的电脑的 CPU 和内存占用率。停用监控后，Discord 中保留最后一次检测结果，请留意时间。
- 单个机器人在同一频道复用状态消息，删除后在下次更新时补发。请保留 `data` 目录中的消息 ID 文件，避免重启后重新发帖。同一程序目录限制为一个运行中的实例。
- 自动识别检查已填目录、运行中的 Java 进程工作目录、程序目录及其附近的子目录。受目录权限、启动脚本和容器影响，自动识别可能找不到目标。这时可以手动选择。若游戏端口后来变更，请重新选择目录或手动改端口。
- 日志频道读取所选目录的 `logs/latest.log`。程序跳过开始监控前已有的内容，识别新出现的玩家进出、进度、服务端启动和停止事件。警告和错误只推送数量。按批次发送，高频日志可能被合并或省略。自定义日志格式或翻译后的事件文字可能无法识别。
- 默认关闭玩家聊天转发。启用前请确认参与者知情且频道可见范围合适。Discord 消息已禁用提及通知。本程序不会执行游戏命令，无需 RCON 或 Query。

## 常见问题

| 现象 | 如何检查 |
| --- | --- |
| 服务器未响应 | 确认是 Java 版且已启动，`enable-status=true`，地址和游戏端口正确。容器或虚拟机请用本机能访问的映射端口。仅看到 Java 进程不能证明服务可用。 |
| 人数显示为横线 | 服务器可能没有返回完整的玩家信息。 |
| 原服务器目录不存在 | 重新选择服务端目录。仅监控状态时可清空日志频道和目录。 |
| Discord 连接失败 | 核对 Token、频道类型、频道 ID、邀请和角色权限，检查网络。底部「运行记录」保留本次会话最近 250 条通知。 |
| 没收到日志 | 检查日志频道、所选目录和 `logs/latest.log` 是否有新增事件。程序不会回放既有聊天。 |

## 隐私与分发

Token 明文保存在运行目录的 `.env` 中，其他选项写入 `config.json`。请限制这两个文件的读取权限。保护好自己的 Token，泄露后应在 Discord 重置它。分享时只复制 `ForgeMonitor.exe` 或打包生成的干净压缩包，勿将整个运行目录发送给他人。

## 从源码运行

使用 Python 3.11 或更新版本，开发测试环境为 Windows 和 Python 3.13。在源码目录打开 PowerShell 后执行

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe desktop.py
```

界面保存后可通过 `.\.venv\Scripts\python.exe bot.py` 只运行命令行机器人。也可以复制 `config.example.json` 为 `config.json` 并编辑，复制 `.env.example` 为 `.env` 并填写 `DISCORD_TOKEN`。未设置本地 Token 时可从同名环境变量读取。

运行离线测试与构建 Windows 版时执行

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip install "pyinstaller>=6.12,<7"
.\.venv\Scripts\python.exe package.py
```

请先关闭旧版程序再构建。项目根目录生成 `ForgeMonitor.exe`，`dist` 中生成 Windows 版和源码版两个独立压缩包。
