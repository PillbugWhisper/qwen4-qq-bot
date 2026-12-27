# Qwen4-35B-A3B + Strata 部署笔记

本文记录本仓库实际使用的部署路径，测试环境为 **RTX 5060 8GB + 32GB RAM + Windows + CUDA 13 版 Strata**。上游 Strata、Qwen4 GGUF 和工具脚本更新后，细节可能需要调整。

> 模型权重、Strata 引擎和转换工具都不在本仓库中。请自行下载，并遵守对应许可。

## 1. 目录约定

```text
C:\Qwen4-35B-A3B\
├─ qwen4_server.py          # 可复制本仓库 qwen4\ 下的文件
├─ qwen4_tok.py
├─ strata_tokenizer.py
├─ model\
│  ├─ Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf   # 主权重约 20.5GB
│  ├─ Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf   # engram 约 11.5GB
│  ├─ qwen4-trunk40.gguf
│  ├─ pack-trunk40\
│  ├─ expert-profile.bin
│  ├─ mtp-rt-iq4nl\
│  └─ mmproj-F16.gguf
├─ strata\
│  └─ engine\
│     ├─ strata.exe
│     └─ strata-vision.exe
└─ tools\                   # Strata 转换脚本
```

C 盘建议留出至少 80GB：两个原始分片约 32GB，转换产物还会占用约 20GB+。

## 2. 下载模型

从 Hugging Face 的 `unsloth/Qwen4-35B-A3B-GGUF` 下载：

- `Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf`
- `Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf`
- `mmproj-F16.gguf`（视觉编码器，约 900MB）

国内网络可使用 `hf-mirror.com`；ModelScope 也有镜像，但以实际可下载速度为准。原始分片必须完整、校验通过后再做拆分。

`mmproj-F16.gguf` 是图片理解必需文件；不装它时，服务仍可文本聊天，但 `QWEN4_VISION=1` 会报告视觉编码器不可用。

## 3. 获取 Strata

1. 打开 <https://github.com/Niko1221/Strata/releases>。
2. 下载与显卡匹配的引擎包。本项目测试的是 `v0.2.26` 的：
   - `strata-q4-lite-0.1.74-windows-x86_64-cuda-cuda13.tar.gz`
   - 可选：`strata-control-0.1.74-windows-x86_64.zip`（本次没有用它启动服务）
3. 解压后确保 `strata.exe` 和 `strata-vision.exe` 位于 `C:\Qwen4-35B-A3B\strata\engine\`。
4. 把 Strata 仓库 `tools/` 下的转换脚本放到 `C:\Qwen4-35B-A3B\tools\`，至少需要：
   - `qwen4_split_gguf.py`
   - `qwen4_mtp_rt.py`
   - `iq_pack.py`
   - 依赖的 `strata_gguf*.py`、`gguf_reader.py`、`strata_quant_tables.py` 等模块

本仓库的 `qwen4/strata_tokenizer.py` 是 Strata 的 MIT 许可 tokenizer 实现，供 `qwen4_tok.py` 使用。也可以直接从 Strata 仓库获取同名文件。

Python 依赖：

```powershell
C:\Python312\python.exe -m pip install -r qwen4\requirements.txt
```

## 4. 生成 Trunk / MTP / Pack

以下命令均在 `C:\Qwen4-35B-A3B` 下执行。

### 4.1 拆分主权重

```powershell
C:\Python312\python.exe tools\qwen4_split_gguf.py `
  --gguf model\Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf `
  --out model\qwen4-trunk40.gguf
```

产物约 19.9GB，包含 1021 个张量。需要足够的内存/磁盘，耗时取决于磁盘速度。

### 4.2 生成 MTP

```powershell
C:\Python312\python.exe tools\qwen4_mtp_rt.py `
  --gguf model\Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf `
  --out model\mtp-rt-iq4nl --experts iq4_nl
```

### 4.3 打包 Pack

```powershell
C:\Python312\python.exe tools\iq_pack.py `
  --gguf model\qwen4-trunk40.gguf `
  --out model\pack-trunk40 --compat-bf16
```

如果报缺失 `regex`，先安装 `regex`。这套流程会生成 `pack-trunk40\`，其中包含 `tokenizer\` 目录；`qwen4_tok.py` 默认从这里读取分词器。

### 4.4 专家文件

`expert-profile.bin` 用于描述专家在显存缓存中的顺序。上游的 `make_profile.py` 可以基于校准数据生成；如果暂时没有校准文件，可用本仓库的均匀 profile 作为回退：

```powershell
C:\Python312\python.exe qwen4\make_uniform_profile.py --out model\expert-profile.bin
```

均匀 profile 只是让模型能跑起来，缓存命中率不如真实校准结果。

## 5. 安装服务文件

可以任选其一：

- 把本仓库 `qwen4\qwen4_server.py`、`qwen4_tok.py`、`strata_tokenizer.py` 复制到 `C:\Qwen4-35B-A3B\`，然后直接运行该目录下的 `qwen4_server.py`；
- 或在启动前设置 `QWEN4_SERVER` 指向仓库中的 `qwen4_server.py`。

模型/引擎目录由 `QWEN4_HOME` 指定，默认 `C:\Qwen4-35B-A3B`。模型目录可用 `QWEN4_MODEL_DIR` 单独覆盖。

## 6. 启动与验证

```powershell
$env:QWEN4_HOME = "C:\Qwen4-35B-A3B"
$env:QWEN4_PYTHON = "C:\Python312\python.exe"
$env:QWEN4_VISION = "1"
C:\Python312\python.exe C:\Qwen4-35B-A3B\qwen4_server.py
```

看到 `READY` / `Open http://...` 后：

```powershell
Invoke-RestMethod http://127.0.0.1:8080/health
```

健康检查应返回 `ready=true`、`vision_ready=true`（如果视觉编码器加载成功）。

最小对话请求：

```powershell
$body = @{
  messages = @(@{ role = "user"; content = "你好，用一句话介绍自己" })
  max_tokens = 128
} | ConvertTo-Json -Depth 5

Invoke-RestMethod -Uri http://127.0.0.1:8080/api/chat `
  -Method Post -ContentType 'application/json; charset=utf-8' `
  -Body ([Text.Encoding]::UTF8.GetBytes($body))
```

OpenAI 兼容接口：

```powershell
$body = @{
  model = "qwen4-35b-a3b"
  messages = @(@{ role = "user"; content = "你好" })
  max_tokens = 128
} | ConvertTo-Json -Depth 5

Invoke-RestMethod -Uri http://127.0.0.1:8080/v1/chat/completions `
  -Method Post -ContentType 'application/json; charset=utf-8' `
  -Body ([Text.Encoding]::UTF8.GetBytes($body))
```

### 图片请求

`/api/chat` 或 `/v1/chat/completions` 的请求体可以带 `images` 数组：

```json
{
  "messages": [{"role": "user", "content": "描述这张图片"}],
  "images": ["data:image/png;base64,...."],
  "max_tokens": 256
}
```

也支持 OpenAI 风格的 `content` 数组（`image_url`）。`qwen4_server.py` 会把图片交给 `strata-vision.exe` 编码，再把视觉 token 插入 Qwen4 的上下文。

## 7. 常见问题

- **8GB 显存不够？** 模型权重按层/专家流式使用，专家缓存占用一部分显存；留给 KV 和视觉的余量很小。减少 `QWEN4_MAX_CTX`、关闭其他 GPU 程序、不要同时开启视觉与长上下文视频任务。
- **内存不足？** 32GB 是紧配置；视频转写、Whisper 和浏览器都会占内存。先关闭视频功能或其他大程序。
- **启动很慢？** 首次启动需要建立专家缓存，1–3 分钟属正常；之后会快一些。
- **找不到 `strata-vision.exe`？** 确认下载的是包含视觉编码器的引擎包，并检查 `strata\engine\` 路径。
- **`tokenizer` 相关报错？** 确认 `pack-trunk40\tokenizer\` 存在，并确认 `QWEN4_TOKENIZER_DIR` 指向正确目录。

## 8. 参考

- Qwen4 GGUF: <https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF>
- Strata: <https://github.com/Niko1221/Strata>
- Strata 发布页: <https://github.com/Niko1221/Strata/releases>
