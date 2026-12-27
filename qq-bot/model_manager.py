# -*- coding: utf-8 -*-
"""Two selectable local backends for the QQ bridge.

r1   : DeepSeek-R1-0528-Qwen3-8B via llama.cpp (Vulkan/CPU)
qwen : Qwen4-35B-A3B via Strata (qwen4_server.py on C:)

Only one backend can occupy 127.0.0.1:8080 at a time (VRAM/RAM budget), so
switching stops the old one before starting the new one.
"""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request


QWEN4_HOME = os.path.abspath(os.environ.get("QWEN4_HOME", r"C:\Qwen4-35B-A3B"))
QWEN4_PYTHON = os.environ.get("QWEN4_PYTHON", sys.executable)
QWEN4_SERVER = os.environ.get("QWEN4_SERVER", "")


class ModelManager:
    def __init__(self, config, config_path, base_dir, logger):
        self.config = config
        self.config_path = config_path
        self.base = base_dir
        self.parent = os.path.dirname(base_dir)
        self.log = logger
        self.lock = threading.RLock()
        # Prefer the backend that is actually running when no choice was saved.
        self.active = config.get("active_model") or self.running_kind() or self._guess_active()
        if self.active not in self.models:
            self.active = "qwen"

        flags = 0x08000000 if os.name == "nt" else 0
        self.flags = flags

    def _guess_active(self):
        name = str(self.config.get("model_name") or "")
        return "qwen" if "qwen4" in name.lower() else "r1"

    @property
    def models(self):
        qwen_py = QWEN4_PYTHON
        qwen_server = QWEN4_SERVER or os.path.join(QWEN4_HOME, "qwen4_server.py")
        if not os.path.exists(qwen_server):
            candidate = os.path.join(self.parent, "qwen4", "qwen4_server.py")
            if os.path.exists(candidate):
                qwen_server = candidate
        return {
            "r1": {
                "label": "DeepSeek-R1-8B",
                "name": "deepseek-r1-8b",
                "url": "http://127.0.0.1:8080/v1/chat/completions",
                "health": "http://127.0.0.1:8080/health",
                "status": None,
                "kind": "r1",
                "timeout": 120,
                "start": None,
                "log": os.path.join(self.base, "model-server.log"),
            },
            "qwen": {
                "label": "Qwen4-35B-A3B",
                "name": "qwen4-35b-a3b",
                "url": "http://127.0.0.1:8080/v1/chat/completions",
                "health": "http://127.0.0.1:8080/health",
                "status": "http://127.0.0.1:8080/api/status",
                "kind": "qwen",
                "timeout": 180,
                "start": [qwen_py, qwen_server],
                "log": os.path.join(QWEN4_HOME, "server.out.log"),
            },
        }

    @property
    def current(self):
        return self.models[self.active]

    def _get(self, url, timeout=2):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                raw = resp.read()
                return resp.status, raw
        except Exception:
            return None, b""

    def _json(self, url, timeout=2):
        code, raw = self._get(url, timeout)
        if code != 200:
            return None
        try:
            return json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            return None

    def online_kind(self, kind):
        m = self.models.get(kind)
        if not m:
            return False
        if kind == "qwen":
            data = self._json(m["status"])
            return bool(data and data.get("ready") is True)
        # llama-server /health is 200 only after the model is loaded
        code, _ = self._get(m["health"])
        return code == 200

    def online(self):
        return self.online_kind(self.active)

    def running_kind(self):
        if self.online_kind("qwen"):
            return "qwen"
        if self.online_kind("r1"):
            return "r1"
        return None

    def _run(self, args, timeout=30):
        try:
            subprocess.run(args, timeout=timeout, creationflags=self.flags,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as exc:
            self.log("命令执行失败 %s: %s" % (args[:2], exc))

    def stop_all(self):
        self.log("正在停止 8080 上的模型服务……")
        # Qwen4: server + its Strata engine
        ps = (
            "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*qwen4_server.py*' } | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
        )
        self._run(["powershell", "-NoProfile", "-Command", ps], timeout=25)
        self._run(["taskkill", "/F", "/IM", "strata.exe", "/T"], timeout=15)
        self._run(["taskkill", "/F", "/IM", "strata-vision.exe", "/T"], timeout=15)
        # DeepSeek-R1 llama.cpp server
        self._run(["taskkill", "/F", "/IM", "llama-server.exe", "/T"], timeout=15)
        for _ in range(20):
            if self.running_kind() is None:
                break
            time.sleep(0.5)
        time.sleep(1)

    def _start_r1(self):
        exe = os.path.join(self.parent, "llama.cpp-vulkan", "llama-server.exe")
        model = os.path.join(self.parent, "models", "DeepSeek-R1-0528-Qwen3-8B-Q4_K_M.gguf")
        if os.path.exists(exe) and os.path.exists(model):
            args = [
                exe, "-m", model, "-c", "8192", "-t", "6", "-tb", "12",
                "-ngl", "99", "-fa", "on", "-np", "1",
                "--host", "127.0.0.1", "--port", "8080",
                "--jinja", "--reasoning-format", "deepseek",
                "--temp", "0.6", "--top-p", "0.95", "--top-k", "20", "--min-p", "0",
            ]
        else:
            exe = os.path.join(self.parent, "llama.cpp", "llama-server.exe")
            if not (os.path.exists(exe) and os.path.exists(model)):
                return False
            args = [
                exe, "-m", model, "-c", "8192", "-t", "10", "-tb", "12",
                "--host", "127.0.0.1", "--port", "8080",
                "--jinja", "--reasoning-format", "deepseek",
                "--temp", "0.6", "--top-p", "0.95", "--top-k", "20", "--min-p", "0",
            ]
        logf = open(os.path.join(self.base, "model-server.log"), "a", encoding="utf-8", buffering=1)
        subprocess.Popen(args, cwd=self.parent, stdout=logf, stderr=logf,
                         creationflags=self.flags)
        return True

    def _start_qwen(self):
        m = self.models["qwen"]
        if not all(os.path.exists(p) for p in m["start"]):
            self.log("找不到 Qwen4 启动文件")
            return False
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        logf = open(m["log"], "a", encoding="utf-8", buffering=1)
        subprocess.Popen(m["start"], cwd=QWEN4_HOME, env=env,
                         stdout=logf, stderr=logf, creationflags=self.flags)
        return True

    def start(self):
        self.log("正在启动 %s……" % self.current["label"])
        if self.active == "r1":
            ok = self._start_r1()
        else:
            ok = self._start_qwen()
        if not ok:
            return False
        for _ in range(int(self.current["timeout"])):
            if self.online():
                self.log("%s 已就绪。" % self.current["label"])
                return True
            time.sleep(1)
        self.log("%s 在 %s 秒内未就绪。" % (self.current["label"], self.current["timeout"]))
        return False

    def ensure(self):
        with self.lock:
            if self.online():
                return True
            # A different model may be holding 8080; stop it first.
            if self.running_kind() and self.running_kind() != self.active:
                self.stop_all()
            return self.start()

    def save_active(self):
        try:
            data = {}
            if os.path.exists(self.config_path):
                with open(self.config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            data["active_model"] = self.active
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self.config["active_model"] = self.active
        except Exception as exc:
            self.log("保存 active_model 失败: %s" % exc)

    def switch(self, name):
        name = (name or "").strip().lower()
        if name in ("deepseek", "deepseek-r1", "r1-8b"):
            name = "r1"
        if name in ("qwen4", "qwen4-35b"):
            name = "qwen"
        with self.lock:
            if name not in self.models:
                return "未知模型：%s。可用：qwen、r1。" % name
            if name == self.active and self.online():
                return "当前已经是 %s，无需切换。" % self.current["label"]
            self.stop_all()
            self.active = name
            self.save_active()
            if self.start():
                return "已切换到 %s，可以继续聊了。" % self.current["label"]
            return "切换到 %s 失败，请查看日志。" % self.current["label"]

    def status_text(self):
        lines = ["当前模型：%s（%s）" % (self.current["label"], self.active), "可用模型："]
        for key, m in self.models.items():
            mark = "  ← 当前" if key == self.active else ""
            lines.append("  %s = %s%s" % (key, m["label"], mark))
        lines.append("切换：发送 #模型 r1 或 #模型 qwen")
        return "\n".join(lines)
