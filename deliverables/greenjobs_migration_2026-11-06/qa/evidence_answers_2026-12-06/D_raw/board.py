import json,urllib.request,sys,re
out={}
for host,site in [("www.greenjobs.ie","ie"),("www.greenjobs.co.uk","uk")]:
    jobs=[];after=None;pages=0;total=None
    while True:
        u=f"https://{host}/api/jobs?view=board&site={site}&limit=100"+(f"&after={after}" if after else "")
        d=json.load(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"gj-evidence-readonly"})))
        pages+=1;jobs+=d["jobs"];total=d["total"];after=d["next"]
        if not after or pages>50: break
    keys=list(jobs[0].keys()) if jobs else []
    res={"total":total,"fetched":len(jobs),"pages_at_100":pages,"keys":keys,"today":d["today"]}
    for kw in ["solar","engineer","ecology"]:
        m=[j for j in jobs if kw in json.dumps(j).lower()]
        mt=[j for j in jobs if kw in (str(j.get("title",""))+" "+str(j.get("employer",""))).lower()]
        res[kw]={"any_field":len(m),"title_or_employer":len(mt),"sample":[(j.get("title"),j.get("closing"),j.get("status")) for j in m[:3]]}
    closings=[j.get("closing") for j in jobs if j.get("closing")]
    res["min_closing"]=min(closings) if closings else None
    res["statuses"]=sorted(set(str(j.get("status")) for j in jobs))
    out[site]=res
json.dump(out,open("board_search.json","w"),indent=1)
print(json.dumps(out,indent=1)[:3500])
