# Qwen4 + Blender 本地建模

用本地 Qwen4-35B-A3B 生成 Blender Python 代码，在 Blender 中自动建模。全部走本机 HTTP，不依赖 Blender MCP、云服务或外部账号。

## 组成

- `blender_bridge.py`：在 Blender 内启动的控制桥。HTTP 监听 `127.0.0.1:8765`，通过 `bpy.app.timers` 在 Blender 主线程执行代码。
- `blender_agent.py`：调用 Qwen4（`127.0.0.1:8080`），让模型输出一个 Python 代码块，再交给桥执行；失败时把 traceback 回喂给模型重试。
- `start-blender-bridge.bat`：启动一个带桥的新 Blender 实例（factory startup，不碰你原来的场景）。
- `model-with-qwen.bat`：命令行建模入口。

## 前置条件

1. Blender 4.2 LTS 已安装，路径写入 `start-blender-bridge.bat`（默认 `C:\Users\xiaos\Desktop\blender-4.2.23-windows-x64\blender.exe`）。
2. Qwen4 服务已启动并可用：
   ```powershell
   C:\Python312\python.exe C:\Qwen4-35B-A3B\qwen4_server.py
   ```
   确认 `http://127.0.0.1:8080/health` 返回 `ready: true`。
3. 使用随项目/本机已安装的 Python 3.12（需要标准库即可，`blender_agent.py` 不依赖第三方包）。

## 启动

推荐方式：双击 `start-blender-bridge.bat`，会启动一个**新的** Blender 窗口并自动加载桥。

如果你要控制**当前已打开**的 Blender（保留已有场景），不要运行 bat，而是在该 Blender 的 Python Console 执行：

```python
exec(open(r"E:\DeepSeek-R1-0528-Qwen3-8B\qwen4-qq-bot\blender\blender_bridge.py", encoding="utf-8").read())
```

桥启动后可用下面的命令确认：

```powershell
Invoke-RestMethod http://127.0.0.1:8765/status
```

## 建模

命令行方式：

```powershell
C:\Python312\python.exe blender_agent.py "创建一个科幻风格的能量塔：圆柱底座、细长塔身、顶部发光的蓝色球体，并添加灰色地面、太阳光和相机。"
```

常用选项：

- `--no-save`：不保存 .blend 副本。
- `--attempts 3`：执行失败后最多让模型修正 3 次（默认 3）。
- `--show-code`：打印 Qwen4 生成的 Python 代码。

默认保存路径：`C:\Qwen4-35B-A3B\blender_outputs\qwen4_model.blend`。可以用环境变量覆盖：

```powershell
$env:QWEN4_URL="http://127.0.0.1:8080"
$env:BLENDER_BRIDGE_URL="http://127.0.0.1:8765"
$env:BLENDER_OUTPUT_DIR="C:\my_models"
```

## 安全设计

- 每次生成的代码在临时空场景 `Qwen4_Temp` 中执行；主场景中原有物体不会被生成脚本的“清空场景”影响。
- 执行成功后，新创建的对象合并到主场景集合 `Qwen4_Model`；旧的 `Qwen4_Model` 会在下一次生成前清除。
- 桥会拒绝明显危险的调用：`bpy.ops.wm.*`、`bpy.data.objects.remove`、`os.system`、`subprocess`、`open()`、`eval()`、`exec()`、`__import__()` 等。
- 这仍然是本地代码执行接口，只监听 `127.0.0.1`，不要暴露到公网，也不要让不可信输入直接调用。

## 接口

```http
GET  /status
POST /execute   {"code": "import bpy\n..."}
POST /reset
POST /save      {"path": "C:\\my_models\\model.blend"}
```

`/status` 返回 Blender 版本、主场景对象数、`Qwen4_Model` 集合中的对象等。

## 已知限制

- Qwen4-35B-A3B 生成的 bpy 代码可能使用不存在的 Blender 属性（例如 `Material.show_transparent`），agent 会捕获 traceback 后重试；仍可能多次失败。
- 复杂模型生成较慢：本机 8GB 显存 + 32GB 内存环境下，一次复杂建模可能 60-120 秒；生成 token 上限已调到 4096，避免长脚本被截断。
- 桥依赖 Blender 的主线程 timer；如果在 Blender 界面里长时间阻塞（例如卡住对话框），请求会排队等待。
- 建议先让 Qwen 生成简单物体/材质，确认流程后再做复杂场景。

## 已验证

- 简单测试：蓝色金属立方体 + 灰色地面 + 太阳光 + 相机，执行成功创建 4 个物体。
- 复杂测试：科幻能量塔（底座、塔身、发光球体、节点、管线、地面、灯光、相机），执行成功创建 46 个物体，并保存 `.blend`。
