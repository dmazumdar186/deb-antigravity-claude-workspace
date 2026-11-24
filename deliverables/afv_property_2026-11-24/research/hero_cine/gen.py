import json,sys,time,shutil,urllib.request
from pathlib import Path
from hf import call,API,UA,HERE
LEDGER=Path("/home/user/deb-antigravity-claude-workspace/deliverables/afv_property_2026-11-24/research/media_ledger.jsonl")
name,img=sys.argv[1],sys.argv[2]
M="kling-video/v4.0/image-to-video"; CAP=1.00; RATE=0.1879
prompt=("Locked-off cinematic shot on a camera dolly: a very slow, perfectly smooth, steady push-in toward the navy front door "
 "of the red-brick terraced house, constant speed, no rotation, no zoom pulse, no cuts. The leaves of the tree at top-left sway gently "
 "in a light breeze and their dappled shadows drift softly across the pavement; the warm golden-hour sunlight shifts very slightly "
 "as a thin cloud passes; tiny dust motes float in the backlit haze. Far in the soft-focus background down the street, a single car "
 "passes slowly and out of frame. The house, brickwork, windows, railings and door stay completely rigid and architecturally stable, "
 "no warping, no morphing. Photoreal, ARRI Alexa anamorphic film look, natural motion, no people, no text.")
neg="morphing, warping, melting, wobbling walls, flicker, people, faces, text, numbers, logos, camera shake, fast motion, zoom jump"
body={"prompt":prompt,"negative_prompt":neg,"image_url":img,"duration":5,"sound":"off","resolution":"1080p","cfg_scale":0.5}
s,e=call("POST",f"{API}/estimate/{M}",body); print("estimate",s,json.dumps(e)[:400])
est=round(RATE*5,4); print(f"computed estimate 1080p 5s = ${est}")
if est>CAP: sys.exit("over cap")
if "--go" not in sys.argv: sys.exit(0)
t0=time.time()
def log(**k):
    row={"ts":time.strftime("%Y-%m-%dT%H:%M:%S"),"task":"hero_cine","name":name,"model":M,"kind":"video","duration":5,"resolution":"1080p",**k}
    with LEDGER.open("a") as f: f.write(json.dumps(row)+"\n"); print(row)
s,sub=call("POST",f"{API}/{M}",body)
if s==403 and sub.get("detail")=="not_enough_credits":
    log(cost_usd=0,error="submit 403: not_enough_credits"); sys.exit(2)
if "request_id" not in sub:
    log(cost_usd=0,error=f"submit {s}: {json.dumps(sub)[:300]}"); sys.exit(1)
print("queued",sub["request_id"])
while time.time()-t0<1500:
    time.sleep(15); s,r=call("GET",sub["status_url"]); st=r.get("status"); print(st,flush=True)
    if st=="completed": break
    if st in ("failed","nsfw","canceled"):
        log(request_id=sub["request_id"],cost_usd=0,secs=round(time.time()-t0),error=f"status {st}: {json.dumps(r)[:200]}"); sys.exit(1)
url=(r.get("video") or {}).get("url")
out=HERE/f"{name}.mp4"
with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":UA}),timeout=300) as x, out.open("wb") as f: shutil.copyfileobj(x,f)
log(request_id=sub["request_id"],cost_usd=est,secs=round(time.time()-t0),error=None,file=str(out),video_url=url)
