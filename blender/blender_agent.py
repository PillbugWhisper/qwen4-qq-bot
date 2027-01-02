"""Ask local Qwen4 to build a Blender model and execute it through the bridge.

Usage:
    C:\\Python312\\python.exe blender_agent.py "做一个带材质的太空飞船"
    C:\\Python312\\python.exe blender_agent.py --no-save "一个蓝色陶瓷杯"

The running Blender instance must have blender_bridge.py started from its
Python Console.  The agent talks to Qwen4 at 127.0.0.1:8080 and to the bridge
at 127.0.0.1:8765.  No network access is used outside localhost.
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

# Windows consoles often use GBK; generated code may contain emoji/✅.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QWEN_URL = os.environ.get("QWEN4_URL", "http://127.0.0.1:8080")
BRIDGE_URL = os.environ.get("BLENDER_BRIDGE_URL", "http://127.0.0.1:8765")
OUT_DIR = os.environ.get("BLENDER_OUTPUT_DIR", r"C:\Qwen4-35B-A3B\blender_outputs")

SYSTEM = """你是 Blender 4.2 的 Python 建模专家，通过 bpy 在已经运行的 Blender 中建模。
你只输出一个 Python 代码块（```python ... ```），不要输出解释、前言或后记。

代码会在 Blender 的一个临时空场景中执行，执行成功后创建的所有物体（网格、曲线、灯光、相机等）会被合并到主场景的 Qwen4_Model 集合；主场景中用户已有的物体不会被影响。
请直接使用 bpy 创建完整模型，必要时使用 math 和 mathutils。给物体、材质、修改器起清晰的名字。
不要读取或写入任何外部文件，不要调用 os、sys、subprocess、shutil，不要使用 open()、eval()、exec()、__import__()，不要调用 bpy.ops.wm.* 或 bpy.data.objects.remove()。
如果用户要求材质、灯光或相机，请一并创建。代码必须是完整可运行的脚本。
"""


def _request(url, payload=None, timeout=60):
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def bridge_status(timeout=20):
    return _request(BRIDGE_URL + "/status", timeout=timeout)


def qwen_chat(messages, max_tokens=4096, timeout=600):
    payload = {
        "messages": messages,
        "max_tokens": max_tokens,
        "reasoning_effort": "off",
    }
    res = _request(QWEN_URL + "/api/chat", payload, timeout=timeout)
    return res.get("reply", "")


def extract_code(text):
    text = text or ""
    blocks = re.findall(r"```(?:python|py|bpy)?\s*(.*?)```", text, flags=re.S | re.I)
    if blocks:
        code = max(blocks, key=len)
    else:
        code = text
    code = code.strip()
    # A common malformed first line from local models.
    code = re.sub(r"^\s*(?:python|bpy)\s*\n", "", code, flags=re.I)
    return code.strip()


def save_blend():
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "qwen4_model.blend")
    return _request(BRIDGE_URL + "/save", {"path": path}, timeout=120)


def main():
    parser = argparse.ArgumentParser(description="Use local Qwen4 to build a Blender model")
    parser.add_argument("prompt", nargs="*", help="建模需求")
    parser.add_argument("--attempts", type=int, default=3, help="代码执行失败后的重试次数")
    parser.add_argument("--no-save", action="store_true", help="不保存 .blend 副本")
    parser.add_argument("--show-code", action="store_true", help="打印生成的代码")
    args = parser.parse_args()
    prompt = " ".join(args.prompt).strip()
    if not prompt:
        prompt = input("描述你要在 Blender 中创建的模型：").strip()
    if not prompt:
        print("没有输入建模需求。")
        return 1

    try:
        print("[1/3] 检查 Blender 桥接...", flush=True)
        st = bridge_status()
        scene = st.get("scene", {})
        print(f"    Blender {scene.get('blender_version', '?')}，当前对象数 {scene.get('object_count', '?')}", flush=True)
    except Exception as exc:
        print("无法连接 Blender 桥接：", exc)
        print(r"请先在 Blender 的 Python Console 执行：")
        print(r"exec(open(r'E:\DeepSeek-R1-0528-Qwen3-8B\qwen4-qq-bot\blender\blender_bridge.py', encoding='utf-8').read())")
        return 2

    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": prompt + "\n\n请直接输出完整的 Python 代码块。"},
    ]
    last_error = None
    code = ""
    result = None
    for attempt in range(1, max(1, args.attempts) + 1):
        print(f"[2/3] 第 {attempt} 次调用 Qwen4 生成代码...", flush=True)
        t0 = time.time()
        try:
            reply = qwen_chat(messages)
        except Exception as exc:
            print("Qwen4 调用失败：", exc)
            return 3
        code = extract_code(reply)
        if args.show_code or attempt > 1:
            print("---- 生成的代码 ----")
            print(code)
            print("---- 代码结束 ----")
        print(f"    模型输出 {len(reply)} 字符，用时 {time.time() - t0:.1f}s；执行中...", flush=True)
        try:
            result = _request(BRIDGE_URL + "/execute", {"code": code}, timeout=300)
        except Exception as exc:
            last_error = str(exc)
            print("    桥接执行请求失败：", last_error, flush=True)
            messages += [
                {"role": "assistant", "content": "```python\n" + code + "\n```"},
                {"role": "user", "content": "Blender 执行请求失败：" + last_error + "\n请给出修正后的完整代码。"},
            ]
            continue
        if result.get("ok"):
            created = result.get("created") or []
            print(f"    执行成功，创建 {len(created)} 个物体。", flush=True)
            break
        last_error = (result.get("stderr") or result.get("error") or "未知错误").strip()
        print("    执行失败：", last_error.splitlines()[-1] if last_error else "未知错误", flush=True)
        messages += [
            {"role": "assistant", "content": "```python\n" + code + "\n```"},
            {"role": "user", "content": "上面的代码在 Blender 执行失败，错误如下：\n" + last_error[-4000:] + "\n请修正后输出完整的新代码块。"},
        ]
    else:
        print("多次尝试仍未成功。")
        return 4

    created = result.get("created") or []
    names = [o.get("name") for o in created]
    print("已创建的物体：", ", ".join(names) if names else "(无)")
    if not args.no_save:
        try:
            saved = save_blend()
            print("已保存 .blend 副本：", saved.get("path"))
        except Exception as exc:
            print("保存 .blend 失败：", exc)
    print("完成。请在 Blender 中查看 Qwen4_Model 集合。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
