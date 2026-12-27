#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
B 站视频理解：下载低清视频 -> 抽取画面帧 -> 语音转写 -> 交给 Qwen4 综合理解。

由 QQ 机器人通过已安装 yt-dlp / faster-whisper / imageio-ffmpeg 的 Python 调用。
stdout 只输出一行 JSON，日志写到 stderr。

用法:
    python bilibili_video.py "<B站链接>" "<用户问题>"
"""
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import wave

BASE_DIR = os.path.abspath(os.environ.get("QWEN4_HOME", r"C:\Qwen4-35B-A3B"))
WORK_ROOT = os.path.join(BASE_DIR, "video_tmp")
CACHE_DIR = os.path.join(BASE_DIR, "video_cache")
WHISPER_DIR = os.path.join(BASE_DIR, "whisper")
QWEN_URL = os.environ.get("QWEN4_CHAT_URL", "http://127.0.0.1:8080/api/chat")
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
BVID_RE = re.compile(r"BV[0-9A-Za-z]{10}")


def log(msg):
    try:
        print("[video] " + str(msg), file=sys.stderr, flush=True)
    except Exception:
        pass


def fail(msg):
    print(json.dumps({"ok": False, "error": str(msg)}, ensure_ascii=True), flush=True)
    sys.exit(1)


def http_text(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Referer": "https://www.bilibili.com/"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def resolve_url(raw):
    raw = (raw or "").strip()
    m = re.search(r"https?://[^\s\u3000]+", raw)
    url = m.group(0) if m else raw
    if "b23.tv" in url:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Referer": "https://www.bilibili.com/"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            url = resp.geturl()
    bv = BVID_RE.search(url) or BVID_RE.search(raw)
    if not bv:
        # 尝试通过短链/页面跳转拿到 BV
        if "bilibili.com/video/" in url:
            tail = url.split("bilibili.com/video/", 1)[1].split("/")[0].split("?")[0]
            if tail.startswith("av"):
                try:
                    data = json.loads(http_text("https://api.bilibili.com/x/web-interface/view?aid=" + tail[2:]))
                    bvid = data.get("data", {}).get("bvid")
                    if bvid:
                        bv = BVID_RE.search(bvid)
                except Exception:
                    pass
        if not bv:
            raise ValueError("没有在消息里找到 B 站视频链接（支持 bilibili.com/video/BV... 和 b23.tv 短链）")
    bvid_ = bv.group(0)
    p = 1
    q = urllib.parse.urlparse(url)
    qs = urllib.parse.parse_qs(q.query)
    try:
        p = max(1, int((qs.get("p") or ["1"])[0]))
    except Exception:
        p = 1
    return bvid_, p


def fetch_meta(bvid_, page):
    data = json.loads(http_text("https://api.bilibili.com/x/web-interface/view?bvid=" + bvid_))
    if data.get("code") != 0:
        raise ValueError("B 站接口返回错误：%s" % data.get("message"))
    d = data.get("data") or {}
    pages = d.get("pages") or []
    sel = None
    for i, pg in enumerate(pages, 1):
        if i == page:
            sel = pg
            break
    if sel is None:
        page = 1
        if pages:
            sel = pages[0]
    title = d.get("title") or bvid_
    if sel and len(pages) > 1 and sel.get("part"):
        title = "%s（P%d %s）" % (title, page, sel.get("part"))
    return {
        "bvid": d.get("bvid") or bvid_,
        "title": title,
        "desc": (d.get("desc") or "")[:800],
        "uploader": (d.get("owner") or {}).get("name") or "",
        "duration": int((sel or {}).get("duration") or d.get("duration") or 0),
        "cid": (sel or {}).get("cid") or d.get("cid"),
        "page": page,
        "url": "https://www.bilibili.com/video/%s?p=%d" % (d.get("bvid") or bvid_, page),
    }


def run_cmd(cmd, cwd=None, timeout=300, what="命令"):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["HF_ENDPOINT"] = env.get("HF_ENDPOINT") or "https://hf-mirror.com"
    p = subprocess.run(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=timeout, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        tail = (p.stderr or p.stdout or "")[-800:]
        raise RuntimeError("%s失败：%s" % (what, tail))
    return p


def download_video(url, tmpdir):
    py = sys.executable
    cache = os.path.join(tmpdir, "yt")
    os.makedirs(cache, exist_ok=True)
    cmd = [
        py, "-m", "yt_dlp", "--no-warnings", "--no-playlist", "--no-progress",
        "--no-part", "--retries", "3", "--socket-timeout", "30",
        "-f", "bv*[height<=480][ext=mp4]+ba[ext=m4a]/b[height<=480]",
        "-o", os.path.join(cache, "%(id)s.%(format_id)s.%(ext)s"),
        url,
    ]
    run_cmd(cmd, timeout=600, what="下载视频")
    videos = glob.glob(os.path.join(cache, "*.mp4"))
    audios = glob.glob(os.path.join(cache, "*.m4a")) + glob.glob(os.path.join(cache, "*.mp3"))
    if not videos:
        raise RuntimeError("视频下载完成但没有找到视频文件")
    videos.sort(key=lambda p: os.path.getsize(p), reverse=True)
    audios.sort(key=lambda p: os.path.getsize(p), reverse=True)
    return videos[0], (audios[0] if audios else None)


def ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError("找不到 ffmpeg（imageio-ffmpeg）：%s" % exc)


def trim_cmd():
    """返回是否安装了 ffmpeg（仅用于诊断）。"""
    return ffmpeg_exe()


def extract_wav(ffmpeg, source, wav_path):
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", source,
           "-ac", "1", "-ar", "16000", "-vn", wav_path]
    run_cmd(cmd, timeout=300, what="提取音频")
    return wav_path


def transcribe(wav_path, zh_hint):
    if not os.path.exists(wav_path) or os.path.getsize(wav_path) < 2000:
        return ""
    os.environ["HF_ENDPOINT"] = os.environ.get("HF_ENDPOINT") or "https://hf-mirror.com"
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
    from faster_whisper import WhisperModel
    import numpy as np
    model = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=6,
                         download_root=WHISPER_DIR)
    with wave.open(wav_path, "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != 16000:
            raise RuntimeError("音频格式不是 16k 单声道 PCM")
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    kwargs = dict(vad_filter=True, beam_size=1, condition_on_previous_text=False)
    if zh_hint:
        kwargs["language"] = "zh"
        kwargs["initial_prompt"] = "这是一期中文视频，可能包含人工智能、电脑硬件等技术术语。"
    segs, info = model.transcribe(data, **kwargs)
    parts = []
    for s in segs:
        text = (s.text or "").strip()
        if text:
            parts.append("[%02d:%02d] %s" % (int(s.start // 60), int(s.start % 60), text))
    log("语音转写完成：%d 段，语言=%s，时长=%.0fs" % (len(parts), getattr(info, "language", "?"), getattr(info, "duration", 0)))
    return "\n".join(parts)


def extract_frames(ffmpeg, video, duration, outdir):
    n = 8 if duration >= 120 else (6 if duration >= 30 else 4)
    frames = []
    os.makedirs(outdir, exist_ok=True)
    dur = max(1.0, float(duration or 1))
    for i in range(n):
        t = dur * (0.05 + 0.90 * i / max(1, n - 1))
        t = max(0.0, min(dur - 0.2, t))
        out = os.path.join(outdir, "frame_%02d.jpg" % i)
        cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-ss", "%.2f" % t,
               "-i", video, "-frames:v", "1", "-vf", "scale='min(512,iw)':-2", "-q:v", "2", out]
        p = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=90)
        if p.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 1000:
            frames.append(out)
    if not frames:
        raise RuntimeError("视频抽帧失败")
    return frames


def qwen_answer(meta, transcript, frames, question):
    prompt = []
    prompt.append("视频信息：标题《%s》，UP主 %s，时长 %d 秒。" % (meta["title"], meta["uploader"], meta["duration"]))
    if meta.get("desc"):
        prompt.append("视频简介：" + meta["desc"])
    prompt.append("下面附有按时间均匀抽取的 %d 帧画面（按时间顺序）和语音转写文本（ASR 可能把专有名词识别错，请结合画面判断）。" % len(frames))
    prompt.append("用户的问题：" + (question or "请总结这个视频的主要内容、关键结论和值得注意的点。"))
    prompt.append("要求：用简体中文回答；结合画面和口播内容；不要编造视频里没有的信息，不确定的地方注明“不确定”；如果用户问的是具体问题，直接回答它，不要只做泛泛总结。")
    prompt.append("提示：B 站视频画面中的字幕/PPT/代码也能帮助判断。")
    prompt.append("[语音转写开始]")
    prompt.append(transcript[:9000] if transcript else "（未能转写语音；请仅根据画面回答，并说明没有语音信息。）")
    prompt.append("[语音转写结束]")
    payload = {
        "messages": [{"role": "user", "content": "\n".join(prompt), "images": frames}],
        "max_tokens": 1000,
        "reasoning_effort": "off",
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(QWEN_URL, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=360) as resp:
        result = json.loads(resp.read().decode("utf-8", errors="replace"))
    answer = (result.get("reply") or "").strip()
    if not answer:
        raise RuntimeError("Qwen4 返回了空回答")
    return answer, result


def main():
    if len(sys.argv) < 2:
        fail("缺少 B 站链接")
    raw = sys.argv[1]
    question = sys.argv[2] if len(sys.argv) > 2 else ""
    t0 = time.time()
    bvid_, page = resolve_url(raw)
    meta = fetch_meta(bvid_, page)
    dur = meta.get("duration") or 0
    if dur > 2400:
        fail("视频太长（%d 分钟），目前先支持 40 分钟以内的视频。" % max(1, dur // 60))
    key = "%s_p%d" % (bvid_, page)
    os.makedirs(WORK_ROOT, exist_ok=True)
    os.makedirs(CACHE_DIR, exist_ok=True)
    cache_file = os.path.join(CACHE_DIR, key + ".txt")
    zh_hint = bool(CJK_RE.search(meta.get("title", "") + meta.get("desc", "")))
    log("开始处理 %s，标题=%s，时长=%ds" % (bvid_, meta["title"], dur))
    tmpdir = tempfile.mkdtemp(prefix="qwen4_video_", dir=WORK_ROOT)
    try:
        video, audio = download_video(meta["url"], tmpdir)
        log("视频下载完成：%s" % os.path.basename(video))
        ff = ffmpeg_exe()
        frames = extract_frames(ff, video, dur, os.path.join(tmpdir, "frames"))
        log("抽帧完成：%d 张" % len(frames))
        transcript = ""
        source = "cache"
        if os.path.exists(cache_file) and os.path.getsize(cache_file) > 50:
            with open(cache_file, "r", encoding="utf-8") as f:
                transcript = f.read()
            log("复用转写缓存")
        else:
            source = "whisper"
            if audio or video:
                wav = os.path.join(tmpdir, "audio16k.wav")
                extract_wav(ff, audio or video, wav)
                transcript = transcribe(wav, zh_hint)
            if transcript:
                with open(cache_file, "w", encoding="utf-8") as f:
                    f.write(transcript)
        log("转写来源=%s，字符数=%d" % (source, len(transcript)))
        answer, result = qwen_answer(meta, transcript, frames, question)
        out = {
            "ok": True,
            "answer": answer,
            "title": meta["title"],
            "uploader": meta["uploader"],
            "duration": dur,
            "bvid": bvid_,
            "page": page,
            "frames": len(frames),
            "transcript_source": source,
            "transcript_chars": len(transcript),
            "elapsed": round(time.time() - t0, 1),
            "tokens": result.get("tokens"),
        }
        print(json.dumps(out, ensure_ascii=False), flush=True)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        log("错误: %r" % exc)
        fail(str(exc))
