"""Weekly Jacob Tyler (JT) campaigns: two always-on Instantly campaigns, fixed copy, spintax on every line.

description: Loads the Medtech and Construction copy, inboxes, schedule and limits into the two existing JT drafts, moves
             held leads out of them, and starts them once the partner's go is recorded. Plan-only by default.
inputs: command check|load|start; --held FILE (one address per line, needed for load --apply); --confirm-go "<partner's words>"
        (start --apply); env INSTANTLY_API_KEY for load/start
outputs: stdout plan; load --apply: .tmp/jt_weekly/backup_<UTC>.json, then PATCHed drafts; start --apply: .tmp/jt_weekly/go_log.jsonl
usage:
    python3 execution/gtm_client_workflows/jt_weekly.py check                          # offline: render and lint every variant
    python3 execution/gtm_client_workflows/jt_weekly.py load --held F [--apply]        # never starts a campaign
    python3 execution/gtm_client_workflows/jt_weekly.py start --confirm-go "..." [--apply]
Directive: directives/gtm_client_workflows/jt_campaign.md
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from execution.lead_sourcing.recruiter_campaign.launch import SPIN, html, req  # noqa: E402

OUT = ROOT / ".tmp/jt_weekly"
TAG = "cebb93b4-b98d-4948-bd99-43b0495fa93f"  # Deb_Oct 6 26: 12 warmed inboxes, in no running campaign
START_DATE = "2027-01-04"  # the partner's holiday pause ends 1 Jan (a Friday)
HELD_NAME = "JT - Held - do not send"
MAX_WORDS = 95


def R(*opts: str) -> str:
    """One spintax line."""
    return "{{RANDOM|" + "|".join(opts) + "}}"


HI = R("Hi {{firstName}},", "Hello {{firstName}},", "{{firstName}},")
# The partner disliked a closing question (12 Nov), so every close is a statement.
CLOSE = R("If you would be interested, I'll set up 15 minutes with Les on the brand and website at {{company}}.",
          "If this is of interest, I'll set up 15 minutes with Les to talk about the brand and website at {{company}}.",
          "If you'd like to talk about the brand and website at {{company}}, I'll set up 15 minutes with Les.")
OPT_OUT = R("If it's not for you, just reply and I won't email again.",
            "If you'd rather not hear from me, reply and I'll stop.",
            "If it's not relevant, reply and I won't write again.")
SIGN = R("Debanjan", "Debanjan Mazumdar", "Best, Debanjan")
ROLE = R("Founder, ProdCraft", "Founder at ProdCraft", "Founder of ProdCraft")
INTRO = R("I'm a referral partner of Jacob Tyler (https://www.jacobtyler.com), a San Diego brand and digital agency Les Kollegian has run since 2000.",
          "I'm a referral partner of Jacob Tyler (https://www.jacobtyler.com), the brand and digital agency Les Kollegian founded in San Diego in 2000.",
          "I work as a referral partner of Jacob Tyler (https://www.jacobtyler.com), Les Kollegian's San Diego brand and digital agency, founded in 2000.")
SUBJECT = R("{{company}} and Jacob Tyler", "Jacob Tyler and {{company}}", "Brand and website at {{company}}")
STEP3 = [HI,
         R("If someone else at {{company}} looks after the brand and website, tell me who and I'll write to them instead.",
           "If a colleague at {{company}} handles the brand and website, send me their name and I'll write to them instead.",
           "If the brand and website sit with someone else at {{company}}, let me know who and I'll contact them instead."),
         R("This is my last email to you about Jacob Tyler.", "This is my last note to you about Jacob Tyler.",
           "I won't follow up with you on Jacob Tyler after this."),
         SIGN, ROLE]

# Every proof line is checked against Jacob Tyler's own case studies and the award page (directive, "Proof sources").
CAMPAIGNS = {
    "med": {
        "id": "d851300f-deaf-4bc1-a54a-3158c1e53b8b", "name": "JT - Medtech - 131126", "new_per_day": 20, "daily_limit": 60,
        "steps": [
            [HI, INTRO,
             R("It was NuVasive's agency of record for six years, and it built SeaSpine's brand and website for the spin-off from Integra.",
               "It spent six years as NuVasive's agency of record and created the brand and website for SeaSpine's spin-off from Integra.",
               "It built SeaSpine's brand and website for the spin-off from Integra, and was NuVasive's agency of record for six years."),
             CLOSE, OPT_OUT, SIGN, ROLE],
            [HI,
             R("One more on Jacob Tyler: the website it built for SeaSpine was named Best Medical Equipment Website in the 2016 Internet Advertising Competition.",
               "Another detail on Jacob Tyler: its SeaSpine website won Best Medical Equipment Website at the 2016 Internet Advertising Competition.",
               "A bit more on Jacob Tyler: its website for SeaSpine took Best Medical Equipment Website in the 2016 Internet Advertising Competition."),
             CLOSE, OPT_OUT, SIGN, ROLE],
            STEP3]},
    "con": {
        "id": "5ae9304d-052f-493a-bfa6-c7cef21e2bba", "name": "JT - Construction - 131126", "new_per_day": 30, "daily_limit": 90,
        "steps": [
            [HI, INTRO,
             R("It redid the logo, messaging and website for Dempsey Construction, a Carlsbad general contractor, and the site won a Bronze at the 2024 AMA San Diego Sandie Awards.",
               "For Dempsey Construction, a general contractor in Carlsbad, it redid the logo, messaging and website; the site took Bronze at the 2024 AMA San Diego Sandie Awards.",
               "Dempsey Construction, a Carlsbad general contractor, had its logo, messaging and website redone by Jacob Tyler, and the site earned Bronze at the 2024 AMA San Diego Sandie Awards."),
             CLOSE, OPT_OUT, SIGN, ROLE],
            [HI,
             R("One more on Jacob Tyler: it rebranded Howell Construction, a Denver general contractor, for its 90th anniversary, from messaging and logo to a new website.",
               "Another example from Jacob Tyler: Howell Construction, a general contractor in Denver, marked its 90th anniversary with new messaging, a modernized logo and a new website.",
               "A bit more on Jacob Tyler: for the 90th anniversary of Howell Construction, a Denver general contractor, it did the messaging, logo and website."),
             CLOSE, OPT_OUT, SIGN, ROLE],
            STEP3]},
}


def render(lines: list[str], pick: list[int], first: str = "Ana", company: str = "Acme Works") -> list[str]:
    out = []
    for line, i in zip(lines, pick):
        t = SPIN.sub(lambda m: re.split(r"\|", m.group(1))[i], line)
        out.append(t.replace("{{firstName}}", first).replace("{{company}}", company))
    return out


def check() -> int:
    """Render every option combination; raise on any broken rule. Returns the number of distinct emails checked."""
    n = 0
    for key, c in CAMPAIGNS.items():
        for si, lines in enumerate([[SUBJECT], *c["steps"]]):
            for line in lines:
                m = SPIN.fullmatch(line)
                opts = m.group(1).split("|") if m else []
                if len(set(opts)) < 3 or any(o != o.strip() for o in opts):
                    raise ValueError(f"{key} part {si}: line is not one 3-way spin: {line[:80]}")
            for pick in itertools.product(range(3), repeat=len(lines)):
                text = "\n".join(render(lines, list(pick)))
                bad = [b for b in ("{", "}", "|", "?", "\u2014", "\u2013", "first_line", "commission", "$") if b in text]
                if bad or len(text.split()) > MAX_WORDS:
                    raise ValueError(f"{key} part {si}: {bad or 'too long'}: {text[:120]}")
                n += 1
    return n


def payload(c: dict) -> dict:
    delays = [3, 4, 1]  # days to wait after steps 1 and 2; the last is unused
    steps = [{"type": "email", "delay": d, "delay_unit": "days",
              "variants": [{"subject": SUBJECT if i == 0 else "", "body": html("\n\n".join(lines))}]}
             for i, (d, lines) in enumerate(zip(delays, c["steps"]))]
    # Name and role sit on consecutive lines.
    for s in steps:
        v = s["variants"][0]
        v["body"] = v["body"].replace(f"<div>{SIGN}</div><div><br /></div>", f"<div>{SIGN}</div>")
    return {"sequences": [{"steps": steps}],
            "campaign_schedule": {"start_date": START_DATE, "schedules": [
                {"name": "US Central mornings", "timing": {"from": "09:00", "to": "13:00"},
                 "days": {str(d): 1 <= d <= 5 for d in range(7)}, "timezone": "America/Chicago"}]},
            "email_tag_list": [TAG], "email_list": [], "daily_limit": c["daily_limit"], "daily_max_leads": c["new_per_day"],
            "text_only": True, "first_email_text_only": True, "open_tracking": False, "link_tracking": False,
            "stop_on_reply": True, "stop_on_auto_reply": False, "stop_for_company": True,
            # Off on purpose: the August campaign put new people first at a low limit and starved its follow-ups.
            "prioritize_new_leads": False,
            "insert_unsubscribe_header": True, "match_lead_esp": True, "allow_risky_contacts": False,
            "disable_bounce_protect": False}


def diff(live: dict, want: dict) -> list[str]:
    """Fields whose live value differs. The API omits false/empty values, so missing equals falsy."""
    out = []
    for k, v in want.items():
        got = live.get(k)
        if k == "sequences":
            a = [(s["delay"], x["subject"], x["body"]) for s in (got or [{"steps": []}])[0]["steps"] for x in s["variants"]]
            b = [(s["delay"], x["subject"], x["body"]) for s in v[0]["steps"] for x in s["variants"]]
            same = a == b
        else:
            same = got == v or (not got and not v)
        if not same:
            out.append(k)
    return out


def leads_of(cid: str) -> list[dict]:
    out, after = [], None
    for _ in range(100):
        j = req("POST", "/leads/list", json={"campaign": cid, "limit": 100, **({"starting_after": after} if after else {})})
        out += j.get("items", [])
        after = j.get("next_starting_after")
        if not after:
            return out
    sys.exit("lead list still paging after 100 pages; refusing a partial decision")


def live(c: dict) -> dict:
    got = req("GET", f"/campaigns/{c['id']}")
    if got["name"] != c["name"]:
        sys.exit(f"campaign id {c['id']} is now called {got['name']!r}; refusing")
    return got


def held_campaign() -> str:
    hits = [x for x in req("GET", "/campaigns", params={"search": HELD_NAME, "limit": 100})["items"] if x["name"] == HELD_NAME]
    if len(hits) > 1:
        sys.exit("several held campaigns with the same name; refusing")
    if hits:
        return hits[0]["id"]
    return req("POST", "/campaigns", json={"name": HELD_NAME, "campaign_schedule": payload(CAMPAIGNS["med"])["campaign_schedule"]})["id"]


def move_held(c: dict, bad: list[dict], to: str) -> None:
    job = req("POST", "/leads/move", json={"campaign": c["id"], "ids": [x["id"] for x in bad], "limit": len(bad),
                                           "filter": "FILTER_VAL_NOT_CONTACTED", "to_campaign_id": to})
    want = {x["email"].lower() for x in bad}
    for _ in range(24):
        time.sleep(5)
        if want <= {x["email"].lower() for x in leads_of(to)}:
            return
    sys.exit(f"{c['name']}: held leads not confirmed in {HELD_NAME!r} (job {job.get('id')}); check before anything else")


def load(held_file: str, apply: bool) -> None:
    if apply and not held_file:
        sys.exit("load --apply needs --held (the exclusion list); pass an empty file only if there is truly nobody to hold")
    held = {x.strip().lower() for x in Path(held_file).read_text().splitlines() if x.strip()} if held_file else set()
    state = {k: (live(c), leads_of(c["id"])) for k, c in CAMPAIGNS.items()}
    for k, (camp, _) in state.items():
        if apply and camp["status"] == 1:
            sys.exit(f"{camp['name']} is running; pause it before loading")
    if apply:
        OUT.mkdir(parents=True, exist_ok=True)
        path = OUT / f"backup_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.json"
        path.write_text(json.dumps({k: {"campaign": s[0], "leads": s[1]} for k, s in state.items()}))
        print("backup", path.relative_to(ROOT))
    for k, c in CAMPAIGNS.items():
        camp, leads = state[k]
        bad = [x for x in leads if x["email"].lower() in held]
        blank = [x for x in leads if x not in bad and not ((x.get("first_name") or "").strip()
                                                            and str((x.get("payload") or {}).get("company") or "").strip())]
        if blank:
            sys.exit(f"{c['name']}: {len(blank)} leads lack a first name or company; the copy would render blank")
        want = payload(c)
        changed = diff(camp, want)
        print(f"{c['name']}: {len(leads)} leads, {len(bad)} to hold, {len(leads) - len(bad)} stay; to change: {changed or 'nothing'}")
        if not apply:
            continue
        if bad:
            move_held(c, bad, held_campaign())
        if changed:
            req("PATCH", f"/campaigns/{c['id']}", json={f: want[f] for f in changed})
        left, now = diff(live(c), want), leads_of(c["id"])
        if left or len(now) != len(leads) - len(bad):
            sys.exit(f"{c['name']}: read-back wrong: fields {left}, {len(now)} leads")
        print(f"  read back OK: {len(now)} leads, status {live(c)['status']}")


def start(go: str, apply: bool) -> None:
    if not go.strip():
        sys.exit("start needs --confirm-go with the partner's own words")
    for c in CAMPAIGNS.values():
        if diff(live(c), payload(c)):
            sys.exit(f"{c['name']}: live settings or copy differ from this file; run load first")
    if not apply:
        print("dry run: both campaigns match this file; add --apply to start them")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "go_log.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "go": go}) + "\n")
    for c in CAMPAIGNS.values():
        if live(c)["status"] != 1:
            req("POST", f"/campaigns/{c['id']}/activate", json={})
        print(c["name"], "status", live(c)["status"])


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["check", "load", "start"])
    ap.add_argument("--held", default="")
    ap.add_argument("--confirm-go", default="")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    print(f"copy OK: {check()} rendered variants")
    if a.command == "load":
        load(a.held, a.apply)
    elif a.command == "start":
        start(a.confirm_go, a.apply)


if __name__ == "__main__":
    main()
