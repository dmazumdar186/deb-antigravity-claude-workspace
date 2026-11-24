"""Keyframe via OpenRouter (Gemini image), 16:9, logs to research/media_ledger.jsonl.
usage: python3 kf.py NAME PROMPT_FILE [--live] [--model M] [--ref IMG]"""

import base64, json, os, sys, time, urllib.request, urllib.error
from pathlib import Path

LEDGER = Path(
    "/home/user/deb-antigravity-claude-workspace/deliverables/afv_property_2026-11-24/research/media_ledger.jsonl"
)
OUT = Path(__file__).parent
args = sys.argv[1:]
name, pf = args[0], args[1]
live = "--live" in args
model = (
    args[args.index("--model") + 1]
    if "--model" in args
    else "google/gemini-3-pro-image"
)
ref = args[args.index("--ref") + 1] if "--ref" in args else None
prompt = Path(pf).read_text()
content = [{"type": "text", "text": prompt}]
if ref:
    content.append(
        {
            "type": "image_url",
            "image_url": {
                "url": "data:image/jpeg;base64,"
                + base64.b64encode(Path(ref).read_bytes()).decode()
            },
        }
    )
body = {
    "model": model,
    "messages": [{"role": "user", "content": content}],
    "modalities": ["image", "text"],
    "image_config": {"aspect_ratio": "16:9", "image_size": "2K"},
    "usage": {"include": True},
}
print(f"model={model} name={name} worst-case $0.25")
if not live:
    print("DRY RUN")
    sys.exit(0)
t0 = time.time()
err = None
cost = 0.0
size = None
try:
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
            "Content-Type": "application/json",
            "X-Title": "workspace-image-gen",
        },
    )
    with urllib.request.urlopen(req, timeout=240) as r:
        data = json.loads(r.read().decode())
    cost = float((data.get("usage") or {}).get("cost") or 0)
    msg = data["choices"][0]["message"]
    imgs = [
        i["image_url"]["url"]
        for i in msg.get("images") or []
        if i["image_url"]["url"].startswith("data:image")
    ]
    if imgs:
        raw = base64.b64decode(imgs[0].split(",", 1)[1])
        p = OUT / f"{name}.png"
        p.write_bytes(raw)
        from PIL import Image

        size = list(Image.open(p).size)
    else:
        err = "no image: " + (msg.get("content") or "")[:200]
except urllib.error.HTTPError as e:
    err = f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}"
except Exception as e:
    err = f"{type(e).__name__}: {e}"
row = {
    "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
    "task": "hero_cine",
    "name": name,
    "model": model,
    "kind": "image",
    "cost_usd": round(cost, 6),
    "secs": round(time.time() - t0, 1),
    "size": size,
    "error": err,
}
with LEDGER.open("a") as f:
    f.write(json.dumps(row) + "\n")
print(json.dumps(row))
