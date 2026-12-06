import json,os,urllib.request
T=os.environ["CLOUDFLARE_API_TOKEN"];A=os.environ["CLOUDFLARE_ACCOUNT_ID"]
def g(p):
    try:
        return json.load(urllib.request.urlopen(urllib.request.Request("https://api.cloudflare.com/client/v4"+p,headers={"Authorization":"Bearer "+T})))
    except urllib.error.HTTPError as e:
        return {"http":e.code,"body":e.read().decode()[:300]}
out={}
for z in ["greenjobs.ie","greenjobs.co.uk"]:
    r=g(f"/zones?name={z}")
    if not r.get("result"): out[z]=r; continue
    zid=r["result"][0]["id"]; o={}
    for s in ["min_tls_version","tls_1_3","ssl","always_use_https","automatic_https_rewrites"]:
        x=g(f"/zones/{zid}/settings/{s}"); o[s]=x.get("result",{}).get("value") if "result" in x else x
    out[z]=o
for b in ["greenjobs-cvs","greenjobs-cvs-staging"]:
    out["r2:"+b]={"managed_domain":g(f"/accounts/{A}/r2/buckets/{b}/domains/managed"),"custom_domains":g(f"/accounts/{A}/r2/buckets/{b}/domains/custom"),"bucket":g(f"/accounts/{A}/r2/buckets/{b}")}
json.dump(out,open("cf_settings.json","w"),indent=1); print(json.dumps(out)[:3000])
