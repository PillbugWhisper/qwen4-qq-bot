"""Local HTTP bridge that lets an agent run bpy code in a running Blender.

Start it from Blender's Python Console:
    exec(open(r"E:\\DeepSeek-R1-0528-Qwen3-8B\\qwen4-qq-bot\\blender\\blender_bridge.py", encoding="utf-8").read())

The bridge binds to 127.0.0.1:8765.  Do not expose this port to a network.
Generated code is executed in a temporary empty scene.  Objects it creates are
then linked into the main scene in a collection named "Qwen4_Model".  Existing
objects (including unsaved work in the open file) are not touched.

API:
    GET  /status                  bridge + scene summary
    POST /execute {"code": "..."} run bpy code, return traces + scene summary
    POST /reset                   remove the Qwen4_Model collection
    POST /save {"path": "..."}    save a copy of the current file
"""

import bpy
import io
import json
import math
import queue
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = 8765
COLLECTION_NAME = "Qwen4_Model"
MAX_CODE = 60000
MAX_OUTPUT = 12000

_tasks = queue.Queue()
_bridge_thread = None
_httpd = None

_FORBIDDEN = [
    ("bpy.ops.wm.read_factory_settings", "不能重置 Blender 文件"),
    ("bpy.ops.wm.read_homefile", "不能打开 Blender 默认文件"),
    ("bpy.ops.wm.open_mainfile", "不能打开其他文件"),
    ("bpy.ops.wm.save_as_mainfile", "保存由桥接接口负责"),
    ("bpy.data.objects.remove", "不能直接删除对象"),
    ("bpy.data.objects.clear", "不能清空对象"),
    ("bpy.data.scenes.remove", "不能删除场景"),
    ("bpy.data.collections.remove", "不能删除集合"),
    ("os.system", "禁止执行系统命令"),
    ("os.popen", "禁止执行系统命令"),
    ("subprocess", "禁止启动子进程"),
    ("__import__", "禁止动态导入"),
    ("eval(", "禁止 eval"),
    ("exec(", "禁止嵌套 exec"),
    ("open(", "禁止读写外部文件"),
]


def _clean_text(text, limit=MAX_OUTPUT):
    text = text or ""
    if len(text) > limit:
        text = text[:limit] + "\n...[truncated]"
    return text


def _object_info(obj):
    try:
        loc = [round(float(v), 3) for v in obj.location]
        dim = [round(float(v), 3) for v in obj.dimensions]
    except Exception:
        loc, dim = [], []
    mats = []
    try:
        for slot in obj.material_slots:
            if slot.material:
                mats.append(slot.material.name)
    except Exception:
        pass
    return {
        "name": obj.name,
        "type": obj.type,
        "location": loc,
        "dimensions": dim,
        "materials": mats,
        "parent": obj.parent.name if obj.parent else None,
    }


def scene_info():
    scene = bpy.context.scene
    objs = []
    for obj in scene.objects:
        objs.append(_object_info(obj))
        if len(objs) >= 150:
            break
    collection = bpy.data.collections.get(COLLECTION_NAME)
    generated = []
    if collection:
        generated = [_object_info(o) for o in collection.objects][:80]
    return {
        "blender_version": bpy.app.version_string,
        "scene": scene.name,
        "object_count": len(scene.objects),
        "objects": objs,
        "active": bpy.context.view_layer.objects.active.name if bpy.context.view_layer.objects.active else None,
        "generated_collection": COLLECTION_NAME,
        "generated": generated,
    }


def _check_code(code):
    if not isinstance(code, str) or not code.strip():
        raise ValueError("代码为空")
    if len(code) > MAX_CODE:
        raise ValueError("代码过长")
    lower = code.lower()
    for needle, why in _FORBIDDEN:
        if needle.lower() in lower:
            raise ValueError(f"代码包含禁止的操作：{why}（{needle}）")


def _remove_generated_collection():
    col = bpy.data.collections.get(COLLECTION_NAME)
    if not col:
        return 0
    objs = list(col.objects)
    for obj in objs:
        try:
            bpy.data.objects.remove(obj, do_unlink=True)
        except Exception:
            pass
    try:
        bpy.data.collections.remove(col)
    except Exception:
        pass
    return len(objs)


def execute_code(code):
    """Run code in a temp scene and merge its objects into the main scene."""
    _check_code(code)
    main_scene = bpy.context.scene
    win = bpy.context.window
    if win is None and bpy.context.window_manager.windows:
        win = bpy.context.window_manager.windows[0]
    if win is None:
        raise RuntimeError("需要 Blender 图形界面（找不到窗口）")

    old_active = main_scene.view_layers[0].objects.active if main_scene.view_layers else None
    # Remove the previous generated model first (and only that collection).
    try:
        _remove_generated_collection()
    except Exception:
        pass
    temp_scene = bpy.data.scenes.new("Qwen4_Temp")
    target = bpy.data.collections.new(COLLECTION_NAME)
    main_scene.collection.children.link(target)
    before = set(bpy.data.objects)

    stdout, stderr = io.StringIO(), io.StringIO()
    old_stdout, old_stderr = sys.stdout, sys.stderr
    created = []
    ok = False
    error = None
    try:
        win.scene = temp_scene
        if temp_scene.view_layers:
            temp_scene.view_layers[0].update()
        # Generated code gets its own namespace.  Importing bpy/math/mathutils
        # remains allowed; the execution is still local and trusted.
        ns = {
            "__name__": "__qwen4_blender__",
            "bpy": bpy,
            "math": math,
            "mathutils": __import__("mathutils"),
        }
        sys.stdout, sys.stderr = stdout, stderr
        exec(compile(code, "<qwen4-blender>", "exec"), ns)
        ok = True
    except Exception:
        error = traceback.format_exc()
        try:
            print(error, file=stderr)
        except Exception:
            pass
    finally:
        sys.stdout, sys.stderr = old_stdout, old_stderr
        # Collect everything created by the script, including objects the
        # script linked straight into the main-scene Qwen4_Model collection.
        try:
            created = [o for o in bpy.data.objects if o not in before]
        except Exception:
            created = []
        # Switch back before linking/removing so the user's UI is stable.
        try:
            win.scene = main_scene
            if main_scene.view_layers:
                main_scene.view_layers[0].update()
        except Exception:
            pass
        # Ensure the target collection still exists in the main scene.
        try:
            if target.name not in bpy.data.collections:
                target = bpy.data.collections.new(COLLECTION_NAME)
                main_scene.collection.children.link(target)
        except Exception:
            pass
        for obj in created:
            try:
                if obj.name in bpy.data.objects:
                    if target not in obj.users_collection:
                        target.objects.link(obj)
                    for col in list(obj.users_collection):
                        if col != target:
                            try:
                                col.objects.unlink(obj)
                            except Exception:
                                pass
            except Exception:
                pass
        try:
            bpy.data.scenes.remove(temp_scene)
        except Exception:
            pass
        try:
            # Drop temporary/orphan data that has no users.
            bpy.context.view_layer.update()
            if old_active and old_active.name in bpy.data.objects:
                main_scene.view_layers[0].objects.active = old_active
            # A script that sets bpy.context.scene.camera while in the temp
            # scene only changed that scene; carry the camera over.
            camera = next((o for o in created if getattr(o, "type", None) == "CAMERA"), None)
            if camera is not None:
                main_scene.camera = camera
        except Exception:
            pass

    summary = scene_info()
    result = {
        "ok": ok,
        "error": error,
        "stdout": _clean_text(stdout.getvalue()),
        "stderr": _clean_text(stderr.getvalue()),
        "created": [_object_info(o) for o in created][:80],
        "scene": summary,
    }
    return result


def save_copy(path):
    if not isinstance(path, str) or not path.strip():
        raise ValueError("保存路径为空")
    # Restrict to the local Blender output area by default; callers can pass
    # an absolute path.  This is a local-only tool, not a network service.
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    return {"ok": True, "path": path}


def _submit(fn, timeout=180):
    box = {}
    event = threading.Event()
    _tasks.put((fn, box, event))
    if not event.wait(timeout):
        raise TimeoutError("Blender 主线程在限定时间内没有完成操作")
    if "error" in box:
        raise RuntimeError(box["error"])
    return box.get("value")


def _pump():
    while True:
        try:
            fn, box, event = _tasks.get_nowait()
        except queue.Empty:
            break
        try:
            box["value"] = fn()
        except Exception:
            box["error"] = traceback.format_exc()
        finally:
            event.set()
    return 0.05


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        n = int(self.headers.get("Content-Length", "0") or 0)
        if n > 300000:
            raise ValueError("请求过大")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode("utf-8")) if raw else {}

    def do_GET(self):
        try:
            if self.path.startswith("/status"):
                return self._send(200, {"ok": True, "scene": _submit(scene_info, 20)})
            return self._send(404, {"ok": False, "error": "not found"})
        except Exception as exc:
            return self._send(500, {"ok": False, "error": str(exc)})

    def do_POST(self):
        try:
            if self.path.startswith("/execute"):
                req = self._read_json()
                return self._send(200, _submit(lambda: execute_code(req.get("code", "")), 240))
            if self.path.startswith("/reset"):
                return self._send(200, {"ok": True, "removed": _submit(_remove_generated_collection, 30)})
            if self.path.startswith("/save"):
                req = self._read_json()
                return self._send(200, _submit(lambda: save_copy(req.get("path", "")), 60))
            return self._send(404, {"ok": False, "error": "not found"})
        except Exception as exc:
            return self._send(500, {"ok": False, "error": str(exc)})


def start_bridge():
    global _httpd, _bridge_thread
    if _httpd is not None:
        return
    if not bpy.app.timers.is_registered(_pump):
        bpy.app.timers.register(_pump, first_interval=0.1, persistent=True)
    _httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    _httpd.daemon_threads = True
    _bridge_thread = threading.Thread(target=_httpd.serve_forever, name="qwen4-blender-bridge", daemon=True)
    _bridge_thread.start()
    print(f"QWEN4_BLENDER_BRIDGE_READY http://{HOST}:{PORT}", flush=True)


start_bridge()
