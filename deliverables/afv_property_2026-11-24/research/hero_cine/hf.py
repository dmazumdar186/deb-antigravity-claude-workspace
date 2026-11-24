import os,json,sys,urllib.request,urllib.error,time
from pathlib import Path
KEY=os.environ.get('HF_API_TOKEN') or os.environ['HIGGSFIELD_API_KEY']
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128 Safari/537.36 afv-hero/1.0"
API="https://api.higgsfield.ai"
HERE=Path(__file__).parent
def call(m,u,b=None,t=60):
    d=json.dumps(b).encode() if b is not None else None
    r=urllib.request.Request(u,data=d,method=m,headers={"Authorization":f"Key {KEY}","User-Agent":UA,"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(r,timeout=t) as x: return x.status,json.loads(x.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try: return e.code,json.loads(e.read().decode() or "{}")
        except Exception: return e.code,{"detail":"non-json"}
def upload(name):
    s,u=call("POST",API+"/files/generate-upload-url",{"content_type":"image/jpeg"})
    data=(HERE/name).read_bytes()
    req=urllib.request.Request(u["upload_url"],data=data,method="PUT",headers=u.get("upload_headers") or {"Content-Type":"image/jpeg"})
    try:
        with urllib.request.urlopen(req,timeout=120) as x: print("PUT",x.status)
    except urllib.error.HTTPError as e: print("PUT err",e.code,e.read().decode()[:400]); return None
    return u["public_url"]
if __name__=="__main__":
    if sys.argv[1]=="upload": print(upload(sys.argv[2]))
