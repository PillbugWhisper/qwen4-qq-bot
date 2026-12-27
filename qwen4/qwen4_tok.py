import json, sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.environ.get('QWEN4_HOME', r'C:\Qwen4-35B-A3B'))
sys.path.insert(0, HERE)
from strata_tokenizer import Tokenizer

P = os.path.abspath(os.environ.get('QWEN4_TOKENIZER_DIR', os.path.join(ROOT, 'model', 'pack-trunk40', 'tokenizer')))

def load_tokenizer():
    vocab = json.load(open(os.path.join(P, 'vocab.json'), encoding='utf-8'))
    tokens = [None] * len(vocab)
    for t, i in vocab.items():
        tokens[i] = t
    merges = open(os.path.join(P, 'merges.txt'), encoding='utf-8').read().splitlines()
    token_types = json.load(open(os.path.join(P, 'token_type.json'), encoding='utf-8'))
    meta = json.load(open(os.path.join(P, 'tokenizer.json'), encoding='utf-8'))
    special = meta.get('special_ids', {})
    return Tokenizer(tokens, merges, token_types, pre=meta.get('pre', 'qwen4'), special_ids=special)

def encode_chat(tok, messages):
    parts = []
    for m in messages:
        role = m.get('role', 'user')
        content = m.get('content', '')
        if isinstance(content, list):
            content = ''.join(x.get('text', '') for x in content if isinstance(x, dict))
        parts.append(f"<|im_start|>{role}\n{content}<|im_end|>\n")
    parts.append('<|im_start|>assistant\n')
    return tok.encode(''.join(parts), parse_special=True)
