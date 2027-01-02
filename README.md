# Qwen4-35B-A3B 本地推理与 QQ 机器人

在 8GB 显存的消费级显卡上运行 **Qwen4-35B-A3B**（MoE，4-bit），提供本地 Web UI / OpenAI 兼容接口，并通过 **NapCat + OneBot 11** 接入 QQ。支持私聊、群聊 @、图片理解、引用图片、合并转发记录、模型切换，以及 B 站视频理解（语音转写 + 关键帧）。

> 本项目只包含集成代码与部署文档，**不包含模型权重、Strata 引擎、NapCat、Python 运行时或任何个人配置**。

## 使用的开源项目与致谢

本项目是在以下开源项目、模型和协议之上做的集成，**与这些项目没有隶属或官方关系**。感谢各项目的作者和贡献者；使用、分发或二次开发时请遵守各自的许可证。

| 项目 | 在本项目中的用途 | 许可证 / 说明 | 链接 |
| --- | --- | --- | --- |
| **Strata** | Qwen4 推理引擎；`qwen4/strata_tokenizer.py` 源自其实现 | MIT | <https://github.com/Niko1221/Strata> |
| **Qwen4-35B-A3B** | 主模型；本项目不重新分发权重 | 模型许可证归 Qwen 团队；Unsloth 量化页标注 Apache-2.0 | <https://huggingface.co/Qwen/Qwen4-35B-A3B> |
| **Unsloth** | Qwen4 GGUF 量化（`UD-IQ4_XS`）与视觉 `mmproj` | Apache-2.0（见模型页） | <https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF> |
| **NapCatQQ** | QQ 协议端，提供 OneBot 11 HTTP API 与事件推送 | 以其仓库许可证为准 | <https://github.com/NapNeko/NapCatQQ> |
| **OneBot 11** | QQ 机器人通信协议 | 社区协议规范 | <https://github.com/botuniverse/onebot-11> |
| **llama.cpp** | 可选的 DeepSeek-R1-8B 推理后端 | MIT | <https://github.com/ggml-org/llama.cpp> |
| **faster-whisper** | B 站视频语音转写 | MIT | <https://github.com/SYSTRAN/faster-whisper> |
| **yt-dlp** | B 站视频下载 | Unlicense | <https://github.com/yt-dlp/yt-dlp> |
| **imageio-ffmpeg** | 提取音频/关键帧所需的 ffmpeg | BSD-2-Clause | <https://github.com/imageio/imageio-ffmpeg> |
| **DeepSeek-R1-8B** | 可选备用模型；本项目不重新分发权重 | 权重许可证归 DeepSeek | <https://huggingface.co/deepseek-ai/DeepSeek-R1-0528-Qwen3-8B> |

更完整的许可证说明、仓库内引用的文件和“不随仓库分发”的边界见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。如果你是本表项目的作者并希望调整署名或链接，欢迎提交 issue。

## 功能

- **Qwen4-35B-A3B 本地服务**：Strata 推理引擎 + 8GB 显存，32K 上下文；OpenAI 兼容 `/v1/chat/completions` 与简单 Web UI。
- **图片理解**：Qwen4 视觉编码器（`mmproj-F16.gguf`），支持 QQ 图片、粘贴图片、引用消息中的图片。
- **引用与合并转发**：读取被回复消息的文字/图片，以及合并转发节点中的文字/图片；过期消息会自动降级。
- **模型选择**：Qwen4 与可选的 DeepSeek-R1-8B（llama.cpp）二选一，两者共用 8080 端口，同一时间只运行一个。
- **QQ 群聊控制**：`#模型`、`#重置`、`#回应` 等指令；可设置群聊是否必须 @ 才回复。
- **B 站视频理解**：`yt-dlp` 下载低清视频，`faster-whisper` 转写，抽取关键帧，交给 Qwen4 综合回答。
- 所有服务默认只监听 `127.0.0.1`。

## 架构

```text
QQ 私聊 / 群聊
   │
   ▼
NapCat (QQ 协议端, OneBot 11)
   ├─ HTTP API  127.0.0.1:3000   ← bot 主动调用发消息
   └─ HTTP POST 127.0.0.1:5700   → bot 接收事件
                        │
                        ▼
                  qq_bot.py
                   ├── Qwen4 服务 127.0.0.1:8080
                   │     └─ strata.exe + strata-vision.exe
                   ├── DeepSeek-R1-8B（可选，llama-server 8080）
                   └── bilibili_video.py
                         ├─ yt-dlp（B 站下载）
                         ├─ faster-whisper（语音转写）
                         └─ 抽取帧 → Qwen4
```

## 测试环境

- Windows 10/11，Python 3.12
- NVIDIA GeForce RTX 5060 8GB（CUDA 13 版 Strata）
- 32GB 系统内存，C 盘 SSD
- Qwen4-35B-A3B，`UD-IQ4_XS`，`mmproj-F16.gguf`（视觉）
- 模型权重约 32GB；专家数据通过 `mmap` 从 SSD 读取
- 实测解码约 37–48 tok/s，具体取决于上下文长度、CPU 和缓存命中
- 32GB 内存 + 8GB 显存可以运行，但余量不大；不建议同时开很多大内存程序
- Qwen4 视觉编码器在 CPU 上运行，图片处理会比文本慢

> 本项目默认配置为 **32K 上下文**。视频里的 1M 上下文演示需要更多内存与更长的预填充时间，本项目没有启用。

## 目录结构

```text
.
├─ qq-bot/
│  ├─ qq_bot.py            # OneBot 11 事件 → 本地模型
│  ├─ model_manager.py     # Qwen4 / R1 模型启停与切换
│  ├─ bilibili_video.py    # B 站下载、ASR、抽帧、调用 Qwen4
│  ├─ config.example.json  # 配置模板（复制为 config.json）
│  └─ requirements.txt     # B 站视频理解依赖
├─ qwen4/
│  ├─ qwen4_server.py      # OpenAI 兼容服务 + Web UI
│  ├─ qwen4_tok.py         # Qwen4 tokenizer 适配
│  ├─ strata_tokenizer.py  # 来自 Strata（MIT）的 tokenizer 实现
│  ├─ make_uniform_profile.py
│  ├─ STRATA-LICENSE
│  └─ requirements.txt
├─ docs/
│  ├─ qwen4-setup.md       # 模型、Strata 与打包转换步骤
│  └─ napcat-setup.md      # NapCat 与 OneBot 配置
├─ THIRD_PARTY_NOTICES.md
└─ LICENSE
```

## 快速开始

### 1. 获取代码

```powershell
git clone https://github.com/PillbugWhisper/qwen4-qq-bot.git
cd qwen4-qq-bot
```

不需要把项目放在 C 盘；模型与引擎建议放在 `C:\Qwen4-35B-A3B`（SSD），代码目录随意。

### 2. 安装 Python 依赖

需要一个完整的 Python 3.12（不要使用 embeddable 版本；视频依赖需要 pip）：

```powershell
C:\Python312\python.exe -m pip install -r qwen4\requirements.txt
C:\Python312\python.exe -m pip install -r qq-bot\requirements.txt
```

`qq-bot\requirements.txt` 是 B 站视频理解所需的 `yt-dlp`、`faster-whisper`、`imageio-ffmpeg`。QQ 机器人本体只使用标准库。

### 3. 准备模型与 Strata

按 [docs/qwen4-setup.md](docs/qwen4-setup.md) 准备模型分片、Trunk、MTP、视觉 `mmproj`、Strata 引擎和打包工具。完成后，`C:\Qwen4-35B-A3B` 至少应包含：

```text
C:\Qwen4-35B-A3B\
├─ qwen4_server.py
├─ qwen4_tok.py
├─ strata_tokenizer.py
├─ model\
│  ├─ Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf
│  ├─ Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf
│  ├─ qwen4-trunk40.gguf
│  ├─ pack-trunk40\
│  ├─ expert-profile.bin
│  ├─ mtp-rt-iq4nl\
│  └─ mmproj-F16.gguf
└─ strata\engine\
   ├─ strata.exe
   └─ strata-vision.exe
```

模型权重不随仓库分发，需要从 Hugging Face / ModelScope 自行下载，并遵守模型许可。

### 4. 启动 Qwen4 服务

```powershell
cd E:\path\to\qwen4-qq-bot
$env:QWEN4_HOME = "C:\Qwen4-35B-A3B"
$env:QWEN4_PYTHON = "C:\Python312\python.exe"
$env:QWEN4_VISION = "1"
C:\Python312\python.exe qwen4\qwen4_server.py
```

启动约需 1–3 分钟（专家缓存首次装载），日志出现 `READY` 后访问：

- Web UI：<http://localhost:8080>
- 健康检查：<http://localhost:8080/health>
- OpenAI 接口：<http://localhost:8080/v1/chat/completions>

如果 `qwen4_server.py` 已经被复制到 `C:\Qwen4-35B-A3B`，也可以直接运行那里的脚本。

### 5. 配置 NapCat

按 [docs/napcat-setup.md](docs/napcat-setup.md) 安装 NapCat，登录机器人 QQ，并配置：

- OneBot HTTP 服务端：`127.0.0.1:3000`
- HTTP 客户端（事件推送）：`http://127.0.0.1:5700/`
- 事件格式使用 array；机器人 QQ 不要设置为上报自身消息

### 6. 配置机器人

```powershell
cd qq-bot
Copy-Item config.example.json config.json
notepad config.json
```

至少修改：

- `bot_uin`：机器人 QQ 号
- `bot_name`：机器人在群里的昵称（用于识别文本形式的 `@昵称`）
- `admin_users`：允许执行 `#模型` / `#回应` 的管理员 QQ 号
- `video_python`：装有视频依赖的 Python，例如 `C:\Python312\python.exe`

`config.json` 已被 `.gitignore` 忽略，**不要提交**。

### 7. 启动机器人

```powershell
$env:QWEN4_HOME = "C:\Qwen4-35B-A3B"
$env:QWEN4_PYTHON = "C:\Python312\python.exe"
$env:QWEN4_SERVER = "E:\path\to\qwen4-qq-bot\qwen4\qwen4_server.py"
C:\Python312\python.exe qq_bot.py
```

若 8080 还没有模型，`qq_bot.py` 会根据 `active_model` 自动启动 Qwen4 或 R1。也可以先手动启动，再启动机器人。

启动后可在 QQ 私聊直接发消息，或在群里 @ 机器人。

## 配置说明

| 字段 | 说明 |
| --- | --- |
| `onebot_api` | OneBot HTTP API，默认 `http://127.0.0.1:3000` |
| `listen_host` / `listen_port` | 机器人接收事件的地址，默认 `127.0.0.1:5700` |
| `model_url` | OpenAI 兼容接口，默认 `http://127.0.0.1:8080/v1/chat/completions` |
| `model_health` | 健康检查地址 |
| `model_name` | 默认模型名 |
| `bot_uin` | 机器人 QQ 号 |
| `bot_name` | 昵称；用于识别纯文本 `@昵称` |
| `admin_users` | 管理员 QQ 列表；**为空表示不限制**，公网/多人群建议填写 |
| `max_tokens` | 单次回复上限 |
| `history_turns` | 私聊/群聊上下文轮数 |
| `rate_limit_seconds` | 用户请求冷却时间 |
| `allow_private` | 是否允许私聊 |
| `allow_groups` | 允许的群号；为空表示允许所有群 |
| `group_require_at` | 群聊普通消息是否必须 @ 机器人 |
| `auto_start_model` | 8080 未启动时是否自动拉起模型 |
| `active_model` | `qwen` 或 `r1` |
| `max_queue` | 等待队列上限 |
| `video_python` | B 站视频脚本使用的 Python |
| `system_prompt` | 系统提示词 |
| `persona` | 可选人设，拼在系统提示词前 |

环境变量：

| 变量 | 用途 |
| --- | --- |
| `QWEN4_HOME` | 模型/引擎目录，默认 `C:\Qwen4-35B-A3B` |
| `QWEN4_PYTHON` | 启动 Qwen4 服务的 Python |
| `QWEN4_SERVER` | `qwen4_server.py` 路径 |
| `QWEN4_MODEL_DIR` | 模型目录，默认 `QWEN4_HOME\model` |
| `QWEN4_VISION` | `1/0`，是否启动视觉编码器 |
| `QWEN4_HOST` / `QWEN4_PORT` | 服务监听地址，默认 `127.0.0.1:8080` |
| `QWEN4_MAX_CTX` | 上下文长度，默认 `32768` |
| `VIDEO_PYTHON` | 视频脚本的 Python（也可在 config 中设置） |

## QQ 指令

- `#模型`：查看当前模型
- `#模型 qwen`：切换到 Qwen4
- `#模型 r1`：切换到 DeepSeek-R1-8B
- `#重置`：清空当前会话上下文
- `#回应` / `#@回应` / `#不用@回应`：查看/设置群聊是否需要 @

管理员指令会校验 `admin_users`。群聊中的普通对话和图片默认需要 @；`#模型` 与 `#回应` 可以直接发送。

## 图片、引用与合并转发

- 图片：直接发送图片，或回复一条带图片的消息。
- 引用：机器人读取被引用消息的文字和图片，再结合当前问题回答。
- 合并转发：读取合并转发节点中的文字和图片；已过期或被删除的消息无法获取。
- 图片理解需要 Qwen4；当前是 R1 时，机器人会提示先切换模型。

## B 站视频理解

发送 `https://www.bilibili.com/video/BV...` 或 `b23.tv` 链接即可。流程：

1. `yt-dlp` 下载低清视频（无登录 Cookie，部分视频可能拿不到）。
2. `faster-whisper` 在 CPU 上转写音频（默认 `small` 模型）。
3. 用 `imageio-ffmpeg` 抽取若干关键帧。
4. 将文字转写和帧一起发送给 Qwen4。
5. 首次运行会下载 Whisper 模型，耗时较长；视频结果会缓存。

限制：

- 没有登录 Cookie，无法获取需要登录/大会员的内容。
- 不支持直播、超长视频；单次处理超时 15 分钟。
- 视频回答需要 Qwen4，切换到 R1 时会拒绝。
- 结果受 ASR 质量、抽帧位置和上下文长度影响。

## 隐私与安全

- 所有服务只绑定 `127.0.0.1`，不要直接暴露到公网。
- 不要提交 `config.json`、`qq-bot.log`、`server.out.log`、NapCat 的 `webui.json`、token 文件、数据库或截图。
- 图片/视频会写入本地临时目录，定期清理 `images/`、`video_cache/`、`video_tmp/`、`vision-tmp/`。
- B 站视频处理会访问外网；如果不需要视频功能，可以卸载视频依赖并忽略相关指令。
- 本项目不提供任何 QQ 账号、模型权重或第三方服务凭据。

## 已知限制

- 32GB 内存 + 8GB 显存是“能跑”的配置，不是宽裕配置；长上下文、视频和多个大程序同时运行容易失败。
- 视觉编码器在 CPU 上运行，图片预处理较慢。
- 模型切换会清空当前对话上下文。
- 不支持语音消息、文件上传和图片生成。
- 依赖 Strata 的特定版本与模型打包格式；上游更新后步骤可能变化。
- 合并转发/引用的可读性取决于 QQ 与 NapCat 是否仍保留原消息。

## 致谢与第三方许可

- Qwen4 / Qwen4-35B-A3B：模型及许可归 Qwen 团队所有。
- Unsloth：GGUF 量化。
- [Strata](https://github.com/Niko1221/Strata)：MIT，推理引擎与 `strata_tokenizer.py`。
- [NapCatQQ](https://github.com/NapNeko/NapCatQQ)：QQ 协议端。
- llama.cpp、faster-whisper、yt-dlp、imageio-ffmpeg。
- 本项目代码采用 MIT 许可；第三方组件许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## License

MIT © 2026 PillbugWhisper
## Blender 建模（可选）

本地 Qwen4 也可以驱动 Blender 自动建模：lender/blender_bridge.py 在 Blender 内提供 localhost 控制桥，lender/blender_agent.py 让 Qwen4 生成 bpy 代码、执行、失败后自动修正，并把结果保存为 .blend。

- 启动桥：运行 lender/start-blender-bridge.bat（会新开一个 factory-startup 的 Blender，不碰你原来的场景），或在已有 Blender 的 Python Console 执行桥脚本。
- 建模：C:\Python312\python.exe blender\blender_agent.py "创建一个科幻能量塔"。
- 详细说明、安全边界和已知限制见 [blender/README.md](blender/README.md)。

该功能只监听 127.0.0.1:8765，需要 Qwen4 服务（127.0.0.1:8080）已启动；不建议暴露到公网。