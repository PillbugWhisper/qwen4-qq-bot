import os, sys, json, time, threading, subprocess, atexit, traceback
import base64, hashlib, shutil, tempfile, uuid, re, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

ROOT = os.path.abspath(os.environ.get('QWEN4_HOME', r'C:\Qwen4-35B-A3B'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from qwen4_tok import load_tokenizer, encode_chat

EXE = os.path.join(ROOT, 'strata', 'engine', 'strata.exe')
VISION_EXE = os.path.join(ROOT, 'strata', 'engine', 'strata-vision.exe')
MODEL = os.path.abspath(os.environ.get('QWEN4_MODEL_DIR', os.path.join(ROOT, 'model')))
PACK = os.path.join(MODEL, 'pack-trunk40')
TRUNK = os.path.join(MODEL, 'qwen4-trunk40.gguf')
PLE = os.path.join(MODEL, 'Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf')
PROF = os.path.join(MODEL, 'expert-profile.bin')
MTP = os.path.join(MODEL, 'mtp-rt-iq4nl')
MMPROJ = os.path.join(MODEL, 'mmproj-F16.gguf')
VISION_DIR = os.path.join(ROOT, 'vision-tmp')
HOST = os.environ.get('QWEN4_HOST', '127.0.0.1')
PORT = int(os.environ.get('QWEN4_PORT', '8080'))
MAX_CTX = int(os.environ.get('QWEN4_MAX_CTX', '32768'))
VISION = os.environ.get('QWEN4_VISION', '1').lower() not in ('0', 'false', 'no', 'off')

ARGS = [EXE, '--pack', PACK, '--native', TRUNK, '--native-dense-gguf', TRUNK,
        '--ple-gguf', PLE, '--expert-profile', PROF, '--expert-cache', 'auto',
        '--ple-io', 'mmap', '--gpu', '0', '--kv', 'int8', '--max-context', str(MAX_CTX),
        '--kv-grow', '--mtp', MTP, '--spec', '2', '--vram-reserve-mib', '384',
        '--prefill', 'auto', '--serve']
if VISION:
    ARGS.append('--vision')

state = {'ready': False, 'error': None, 'loading': True, 'engine': None, 'tps': 0,
         'vision_ready': False, 'vision_error': None, 'vision_proc': None}
gen_lock = threading.Lock()
vision_lock = threading.Lock()
tok = None
vision_cache = {}


def engine_log(msg):
    print(time.strftime('[%H:%M:%S]'), msg, flush=True)

def start_engine():
    err = open(os.path.join(ROOT, 'strata-server.err.log'), 'w', encoding='utf-8', errors='replace')
    p = subprocess.Popen(ARGS, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
                         bufsize=1, text=True, encoding='utf-8', errors='replace')
    state['engine'] = p
    t0 = time.time()
    while True:
        line = p.stdout.readline()
        if not line:
            if p.poll() is not None:
                state['error'] = 'engine exited: ' + str(p.returncode)
                state['loading'] = False
                return
            time.sleep(0.1)
            continue
        line = line.strip()
        if line:
            engine_log('ENGINE ' + line[:200])
        if line.startswith('READY'):
            state['ready'] = True
            state['loading'] = False
            engine_log(f'engine ready in {time.time()-t0:.1f}s')
            return

def start_vision():
    if not VISION or not os.path.exists(VISION_EXE) or not os.path.exists(MMPROJ):
        state['vision_error'] = 'vision encoder files missing'
        return
    with vision_lock:
        p = state.get('vision_proc')
        if p is not None and p.poll() is None:
            return
        os.makedirs(VISION_DIR, exist_ok=True)
        err = open(os.path.join(ROOT, 'vision.err.log'), 'w', encoding='utf-8', errors='replace')
        args = [VISION_EXE, '--mmproj', MMPROJ, '--model', TRUNK,
                '--threads', '6', '--max-tokens', '768']
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
                                bufsize=1, text=True, encoding='utf-8', errors='replace')
        line = proc.stdout.readline().strip()
        if not line.startswith('READY'):
            state['vision_error'] = 'vision encoder failed: ' + line
            proc.kill()
            return
        state['vision_proc'] = proc
        state['vision_ready'] = True
        state['vision_error'] = None
        engine_log('vision encoder ready')


def _load_image(source):
    if source.startswith('data:'):
        return base64.b64decode(source.split(',', 1)[1])
    if source.startswith(('http://', 'https://')):
        req = urllib.request.Request(source, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    path = source[7:] if source.startswith('file://') else source
    if os.path.isfile(path):
        with open(path, 'rb') as f:
            return f.read()
    raise ValueError('image must be a data URL, http(s) URL or local file path')


def _normalize_image(data):
    if data[:3] == b'\xff\xd8\xff' or data[:8] == b'\x89PNG\r\n\x1a\n' or data[:2] == b'BM' \
            or data[:6] in (b'GIF87a', b'GIF89a'):
        return data
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    im.load()
    if im.mode in ('RGBA', 'LA') or (im.mode == 'P' and 'transparency' in im.info):
        im = im.convert('RGBA')
        bg = Image.new('RGB', im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    elif im.mode != 'RGB':
        im = im.convert('RGB')
    out = io.BytesIO()
    im.save(out, format='PNG')
    return out.getvalue()


def encode_image(source):
    data = _normalize_image(_load_image(source))
    key = hashlib.sha256(data).hexdigest()[:32]
    if key in vision_cache:
        return vision_cache[key]
    if not state.get('vision_ready'):
        start_vision()
    with vision_lock:
        proc = state.get('vision_proc')
        if proc is None or proc.poll() is not None:
            raise RuntimeError('vision encoder not ready: ' + str(state.get('vision_error')))
        os.makedirs(VISION_DIR, exist_ok=True)
        img = os.path.join(VISION_DIR, key + '.img')
        out = os.path.join(VISION_DIR, key + '.sve')
        with open(img, 'wb') as f:
            f.write(data)
        proc.stdin.write('ENC ' + img + ' ' + out + '\n')
        proc.stdin.flush()
        line = proc.stdout.readline().strip()
        try:
            os.remove(img)
        except OSError:
            pass
        if not line.startswith('OK'):
            raise RuntimeError('image encode failed: ' + line)
        ntokens = int(line.split()[1])
        vision_cache[key] = (out, ntokens)
        return out, ntokens


def split_content(m):
    content = m.get('content', '')
    images = list(m.get('images') or [])
    if isinstance(content, list):
        texts = []
        for part in content:
            if not isinstance(part, dict):
                continue
            ptype = part.get('type')
            if ptype == 'text':
                texts.append(str(part.get('text', '')))
            elif ptype == 'image_url':
                iu = part.get('image_url')
                if isinstance(iu, dict):
                    if iu.get('url'):
                        images.append(iu['url'])
                elif isinstance(iu, str):
                    images.append(iu)
            elif ptype in ('image', 'input_image'):
                iu = part.get('image') or part.get('source') or {}
                if isinstance(iu, dict):
                    images.append(iu.get('url') or iu.get('path') or iu.get('data') or '')
                elif isinstance(iu, str):
                    images.append(iu)
        content = ''.join(texts)
    content = str(content or '')
    images = [x for x in images if x]
    if images:
        content = content.replace('[图片]', '').strip()
    return content, images


def build_prompt(messages, effort='off'):
    parts = ['<|im_start|>system\nReasoning effort is set to ' + effort + '.<|im_end|>\n']
    all_images = []
    for m in messages:
        role = m.get('role', 'user')
        content, imgs = split_content(m)
        prefix = ''
        if imgs:
            prefix = '<|vision_start|>' + '<|image_pad|>' * len(imgs) + '<|vision_end|>\n'
            all_images.extend(imgs)
        if role == 'assistant':
            parts.append('<|im_start|>assistant\n<think></think>' + content + '<|im_end|>\n')
        else:
            parts.append('<|im_start|>' + role + '\n' + prefix + content + '<|im_end|>\n')
    parts.append('<|im_start|>assistant\n' + ('<think></think>' if effort == 'off' else '<think>'))
    return tok.encode(''.join(parts), parse_special=True), all_images


def generate(messages, max_tokens=512, top_level_images=None, effort='off'):
    with gen_lock:
        if not state['ready'] or state['engine'] is None or state['engine'].poll() is not None:
            raise RuntimeError('engine not ready')
        if top_level_images:
            for m in reversed(messages):
                if m.get('role') == 'user':
                    m = dict(m)
                    m['images'] = list(m.get('images') or []) + list(top_level_images)
                    messages = list(messages)
                    messages[-1] = m
                    break
        ids, images = build_prompt(messages, effort)
        embfile = None
        if images:
            encoded = [encode_image(src) for src in images]
            start, pad = 248053, 248056
            out, k = [], 0
            for j, t in enumerate(ids):
                if t == pad and k < len(encoded) and j > 0 and ids[j-1] in (start, pad):
                    out += [pad] * encoded[k][1]
                    k += 1
                else:
                    out.append(t)
            if k != len(encoded):
                raise RuntimeError('prompt and images do not match')
            ids = out
            embfile = os.path.join(VISION_DIR, 'req-' + uuid.uuid4().hex[:12] + '.sve')
            with open(embfile, 'wb') as f:
                for path, _ in encoded:
                    with open(path, 'rb') as g:
                        shutil.copyfileobj(g, f)
        budget = max(256, MAX_CTX - max_tokens - 16)
        if len(ids) > budget:
            ids = ids[-budget:]
        p = state['engine']
        if embfile:
            cmd = 'GENI ' + str(int(max_tokens)) + ' ' + embfile + ' ' + ','.join(map(str, ids))
        else:
            cmd = 'GEN ' + str(int(max_tokens)) + ' ' + ','.join(map(str, ids))
        p.stdin.write(cmd + '\n')
        p.stdin.flush()
        out = []
        t0 = time.time()
        while True:
            line = p.stdout.readline()
            if not line:
                raise RuntimeError('engine EOF')
            line = line.strip()
            if line.startswith('T '):
                try:
                    out.append(int(line.split()[1]))
                except Exception:
                    pass
            elif line.startswith('DONE'):
                break
            elif line.startswith('ERR'):
                raise RuntimeError(line)
        if embfile:
            try:
                os.remove(embfile)
            except OSError:
                pass
        text = tok.decode(out)
        state['tps'] = len(out) / max(0.001, time.time() - t0)
        return text, len(out), time.time() - t0

def clean(text):
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.S)
    for s in ('<|im_end|>', '<|im_start|>', '<|endoftext|>', '<|vision_start|>', '<|image_pad|>',
              '<|vision_end|>', '<think>', '</think>'):
        text = text.replace(s, '')
    return text.strip()

HTML = r'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Qwen4-35B-A3B · 本地推理</title>
<style>
*{box-sizing:border-box} body{margin:0;background:#f5f6fa;color:#1f2329;font-family:system-ui,"Segoe UI","Microsoft YaHei",sans-serif}
#app{max-width:900px;margin:0 auto;height:100vh;display:flex;flex-direction:column}
header{padding:16px 20px;border-bottom:1px solid #e5e7eb;background:#fff;display:flex;align-items:center;gap:10px}
header h1{font-size:16px;margin:0;font-weight:600}
.badge{font-size:12px;padding:2px 8px;border-radius:99px;background:#e8f0ff;color:#2563eb}
#status{font-size:12px;color:#6b7280;margin-left:auto}
#log{flex:1;overflow-y:auto;padding:24px 20px}
.msg{display:flex;gap:10px;margin-bottom:18px;align-items:flex-start}
.msg.user{flex-direction:row-reverse}
.avatar{width:32px;height:32px;border-radius:50%;background:#2563eb;color:#fff;display:flex;align-items:center;justify-content:center;font-size:13px;flex:none}
.msg.assistant .avatar{background:#10b981}
.bubble{max-width:78%;background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:10px 14px;line-height:1.65;white-space:pre-wrap;word-break:break-word;font-size:14px}
.msg.user .bubble{background:#2563eb;color:#fff;border-color:#2563eb}
footer{border-top:1px solid #e5e7eb;background:#fff;padding:12px 20px;display:flex;gap:10px;align-items:center}
#input{flex:1;resize:none;border:1px solid #d1d5db;border-radius:10px;padding:10px 12px;font-size:14px;font-family:inherit;outline:none;max-height:160px}
#pick{background:#eef2ff;color:#2563eb;padding:10px 12px}
#thumbWrap{position:relative;flex:none}
#thumb{height:44px;width:44px;object-fit:cover;border-radius:8px;border:1px solid #d1d5db;display:block}
#thumbWrap button{position:absolute;top:-7px;right:-7px;padding:0;width:18px;height:18px;border-radius:50%;font-size:12px;line-height:18px;background:#111827}
#input:focus{border-color:#2563eb}
button{background:#2563eb;color:#fff;border:0;border-radius:10px;padding:0 18px;font-size:14px;cursor:pointer}
button:disabled{opacity:.5;cursor:not-allowed}
</style>
</head>
<body>
<div id="app">
<header><h1>Qwen4-35B-A3B</h1><span class="badge">本地推理 · Q4</span><span id="status">正在加载模型…</span></header>
<div id="log">
  <div class="msg assistant"><div class="avatar">Q</div><div class="bubble">你好，我是 Qwen4-35B-A3B。今天想聊什么？</div></div>
</div>
<footer>
<input type="file" id="file" accept="image/*" hidden>
<button id="pick" type="button">图片</button>
<div id="thumbWrap" hidden><img id="thumb" alt=""><button id="clearImg" type="button">×</button></div>
<textarea id="input" rows="1" placeholder="输入消息，Enter 发送，Shift+Enter 换行…"></textarea><button id="send">发送</button></footer>
</div>
<script>
const log=document.getElementById('log'), input=document.getElementById('input'), send=document.getElementById('send'), statusEl=document.getElementById('status');
const fileEl=document.getElementById('file'), pick=document.getElementById('pick'), thumbWrap=document.getElementById('thumbWrap'), thumb=document.getElementById('thumb'), clearImg=document.getElementById('clearImg');
let history=[], pendingImage=null;
pick.onclick=()=>fileEl.click();
fileEl.onchange=()=>{const f=fileEl.files[0]; if(!f)return; const rd=new FileReader(); rd.onload=()=>{pendingImage=rd.result; thumb.src=rd.result; thumbWrap.hidden=false; input.focus()}; rd.readAsDataURL(f)};
clearImg.onclick=()=>{pendingImage=null; thumbWrap.hidden=true; fileEl.value=''};
async function poll(){try{const r=await fetch('/api/status');const s=await r.json();
  if(s.ready){statusEl.textContent='就绪 · '+s.tps.toFixed(0)+' tok/s';}
  else if(s.error){statusEl.textContent='错误：'+s.error;}
  else{statusEl.textContent='正在加载模型…'; setTimeout(poll,2000);} }catch(e){setTimeout(poll,2000)}}
poll();
function add(role,text){const d=document.createElement('div');d.className='msg '+role;d.innerHTML='<div class="avatar">'+(role==='user'?'我':'Q')+'</div><div class="bubble"></div>';d.querySelector('.bubble').textContent=text;log.appendChild(d);log.scrollTop=log.scrollHeight;return d}
async function ask(){const text=input.value.trim(); if((!text&&!pendingImage)||send.disabled)return;
  input.value=''; input.style.height='auto'; send.disabled=true;
  const msg={role:'user',content:text||'请描述这张图片，用中文回答。'};
  if(pendingImage) msg.images=[pendingImage];
  history.push(msg); add('user',(pendingImage?'[图片] ':'')+(text||'请描述这张图片'));
  pendingImage=null; thumbWrap.hidden=true; fileEl.value='';
  const wait=add('assistant','思考中…');
  try{
    const r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({messages:history,max_tokens:512})});
    const data=await r.json();
    if(!r.ok) throw new Error(data.error||('HTTP '+r.status));
    wait.querySelector('.bubble').textContent=data.reply;
    history.push({role:'assistant',content:data.reply});
    if(history.length>12) history=history.slice(-12);
  }catch(e){wait.querySelector('.bubble').textContent='出错：'+e.message}
  send.disabled=false; input.focus();
}
send.onclick=ask;
input.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();ask()}});
input.addEventListener('input',()=>{input.style.height='auto';input.style.height=Math.min(input.scrollHeight,160)+'px'});
</script>
</body>
</html>'''

class H(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass
    def _send(self, code, body, ctype='application/json; charset=utf-8'):
        b = body.encode('utf-8') if isinstance(body, str) else body
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    def do_GET(self):
        if self.path.startswith('/api/status'):
            return self._send(200, json.dumps({'ready': state['ready'], 'loading': state['loading'], 'error': state['error'], 'tps': state['tps'], 'vision': state.get('vision_ready', False)}))
        if self.path.startswith('/health'):
            return self._send(200, json.dumps({'status': 'ok', 'ready': state['ready'], 'vision': state.get('vision_ready', False)}))
        if self.path.startswith('/v1/models'):
            return self._send(200, json.dumps({'object': 'list', 'data': [{'id': 'qwen4-35b-a3b', 'object': 'model', 'owned_by': 'local', 'input_modalities': ['text', 'image'] if state.get('vision_ready') else ['text']}]}))
        if self.path.startswith('/'):
            return self._send(200, HTML, 'text/html; charset=utf-8')
        return self._send(404, '{}')
    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length', '0'))
            req = json.loads(self.rfile.read(n) or b'{}')
            if self.path.startswith('/api/chat'):
                if not state['ready']:
                    return self._send(503, json.dumps({'error': '模型仍在加载'}, ensure_ascii=False))
                text, nt, dt = generate(req.get('messages', []), int(req.get('max_tokens', 512)), req.get('images'), str(req.get('reasoning_effort') or 'off'))
                return self._send(200, json.dumps({'reply': clean(text), 'tokens': nt, 'seconds': round(dt, 2)}, ensure_ascii=False))
            if self.path.startswith('/v1/chat/completions'):
                if not state['ready']:
                    return self._send(503, json.dumps({'error': {'message': 'model loading'}}))
                text, nt, dt = generate(req.get('messages', []), int(req.get('max_tokens', 512)), req.get('images'), str(req.get('reasoning_effort') or 'off'))
                return self._send(200, json.dumps({'id': 'chatcmpl-local', 'object': 'chat.completion', 'created': int(time.time()), 'model': 'qwen4-35b-a3b',
                    'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': clean(text)}, 'finish_reason': 'stop'}],
                    'usage': {'prompt_tokens': 0, 'completion_tokens': nt, 'total_tokens': nt}}, ensure_ascii=False))
            return self._send(404, '{}')
        except Exception as e:
            traceback.print_exc()
            return self._send(500, json.dumps({'error': str(e)}, ensure_ascii=False))

def main():
    global tok
    tok = load_tokenizer()
    if VISION:
        try:
            start_vision()
        except Exception:
            state['vision_error'] = traceback.format_exc()
            engine_log('vision init failed: ' + state['vision_error'][-300:])
    t = threading.Thread(target=start_engine, daemon=True)
    t.start()
    srv = ThreadingHTTPServer((HOST, PORT), H)
    srv.daemon_threads = True
    print(f'Open http://{HOST}:{PORT}  (loading model, first start takes ~2 min)', flush=True)
    try:
        srv.serve_forever()
    finally:
        p = state.get('engine')
        if p and p.poll() is None:
            try:
                p.stdin.write('STOP\n'); p.stdin.flush(); p.terminate()
            except Exception:
                pass

if __name__ == '__main__':
    main()
