"""Growth Intelligence Agent: the performance database and learning loop for the daily run.

Everything is incremental and deterministic, so the Claude session only reads short outputs.

  python pipeline/growth.py plan                 -> what today's run must do (analytics call querystring, reports due)
  python pipeline/growth.py ingest-stats FILE    -> store a YouTube /videos response (snapshots + 24h/72h/7d/30d checkpoints)
  python pipeline/growth.py ingest-analytics FILE [demographics|countries]
                                                 -> store a YouTube Analytics response (per-video retention, or audience)
  python pipeline/growth.py insights             -> recompute patterns + experiments, write state/growth-insights.md
  python pipeline/growth.py brief                -> compact JSON brief for the Research/Script/Production steps
  python pipeline/growth.py report weekly|monthly -> JSON {subject, body} for the Gmail report, marks it sent with `sent`
  python pipeline/growth.py sent weekly|monthly  -> record that the report email went out (no duplicates)

Database: state/perf.json. Experiments: state/experiments.json. Human-readable summary: state/growth-insights.md.
"""
import datetime as dt, json, os, statistics, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
PERF = os.path.join(ROOT, "state", "perf.json")
EXP = os.path.join(ROOT, "state", "experiments.json")
PUB = os.path.join(ROOT, "state", "published.json")
INSIGHTS = os.path.join(ROOT, "state", "growth-insights.md")
HIST = os.path.join(ROOT, "state", "topic-history.md")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
CHECKPOINTS = [("24h", 24), ("72h", 72), ("7d", 168), ("30d", 720)]
HOOK_STYLES = ["question", "shock-stat", "myth-bust", "you-challenge", "countdown", "bold-claim"]
CATEGORIES = ["body-habit", "body-myth", "brain-mind", "food-drink", "health-environment", "extreme-what-if"]
MIN_PER_ARM = 3          # videos with 72h data per arm before an experiment can conclude
WIN_MARGIN = 0.20        # median views must beat the other arm by 20% (and retention not drop) to win


def now():
    return dt.datetime.now(dt.timezone.utc)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(s):
    return dt.datetime.strptime(s.replace(".000", "")[:19] + "Z", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def load(p, default):
    return json.load(open(p)) if os.path.exists(p) else default


def save(p, d):
    tmp = p + ".tmp"
    json.dump(d, open(tmp, "w"), indent=1, ensure_ascii=False)
    os.replace(tmp, p)


def db():
    return load(PERF, {"videos": {}, "audience": {}, "reports": {}})


def experiments():
    return load(EXP, {"active": None, "queue": [], "done": [], "defaults": {}})


def features_for(vid):
    """Read the features of a video from its queue spec (what the Script/Production steps decided)."""
    p = os.path.join(ROOT, "queue", f"{vid}.json")
    if not os.path.exists(p):
        return {}
    s = json.load(open(p))
    lines = s.get("lines", [])
    words = sum(len(l.get("text", "").split()) for l in lines)
    return {"topic": s.get("topic"), "category": s.get("category"), "hook_style": s.get("hook_style"),
            "hook": lines[0]["text"] if lines else None, "structure": s.get("structure") or "hook-facts-loop",
            "words": words, "lines": len(lines), "length_scale": s.get("length_scale", 0.95),
            "dark_scenes": sum(1 for l in lines if l.get("scene") == "dark"),
            "pills": sum(1 for l in lines if l.get("pill")), "experiment": s.get("experiment")}


def link_published(d):
    """Attach our own videos (published.json) to their YouTube ids, with features from the spec."""
    pub = load(PUB, {}).get("videos", {})
    for vid, v in pub.items():
        yt = v.get("done", {}).get("youtube")
        if not yt:
            continue
        rec = d["videos"].setdefault(yt["post_id"], {"snaps": [], "checkpoints": {}})
        rec["vid"] = vid
        rec.setdefault("published_at", yt["at"])
        f = features_for(vid)
        if f:
            rec["features"] = {**rec.get("features", {}), **f}


def cmd_ingest_stats(path):
    raw = json.load(open(path))
    items = raw.get("items") if isinstance(raw, dict) else raw
    if items is None and isinstance(raw, dict):
        items = raw.get("body", {}).get("items", [])
    d = db(); link_published(d); t = now(); n = 0
    for it in items:
        st = it.get("statistics", {}); sn = it.get("snippet", {})
        rec = d["videos"].setdefault(it["id"], {"snaps": [], "checkpoints": {}})
        if sn.get("title"): rec["title"] = sn["title"]
        if sn.get("publishedAt"): rec["published_at"] = sn["publishedAt"][:19] + "Z"
        dur = it.get("contentDetails", {}).get("duration")
        if dur: rec.setdefault("features", {})["duration_s"] = iso_dur(dur)
        v, l, c = int(st.get("viewCount", 0)), int(st.get("likeCount", 0)), int(st.get("commentCount", 0))
        rec["snaps"].append([iso(t), v, l, c]); rec["snaps"] = rec["snaps"][-60:]
        if rec.get("published_at"):
            age = (t - parse(rec["published_at"])).total_seconds() / 3600
            for name, hrs in CHECKPOINTS:
                # first snapshot taken at or after the checkpoint age (up to 2x late) becomes the checkpoint
                if name not in rec["checkpoints"] and hrs <= age <= hrs * 2 + 24:
                    rec["checkpoints"][name] = {"views": v, "likes": l, "comments": c, "age_h": round(age, 1)}
            f = rec.setdefault("features", {})
            f.setdefault("publish_hour_ist", parse(rec["published_at"]).astimezone(IST).hour)
        n += 1
    save(PERF, d); print(f"stored {n} snapshots")


def iso_dur(s):
    s = s.replace("PT", ""); m = 0; sec = 0
    if "M" in s: m, s = s.split("M"); m = int(m)
    if "S" in s: sec = int(s.replace("S", "") or 0)
    return m * 60 + sec


def cmd_ingest_analytics(path, kind="videos"):
    raw = json.load(open(path))
    body = raw.get("body", raw) if isinstance(raw, dict) else raw
    cols = [c["name"] for c in body.get("columnHeaders", [])]
    rows = [dict(zip(cols, r)) for r in body.get("rows", []) or []]
    d = db(); t = iso(now())
    if kind == "videos":
        for r in rows:
            rec = d["videos"].setdefault(r["video"], {"snaps": [], "checkpoints": {}})
            rec["analytics"] = {k: r[k] for k in r if k != "video"} | {"at": t}
    else:
        d["audience"][kind] = {"at": t, "rows": rows[:25]}
    save(PERF, d); print(f"stored {len(rows)} {kind} rows")


def score(rec):
    cp = rec.get("checkpoints", {})
    for k in ("72h", "24h"):
        if k in cp:
            return cp[k]["views"], k
    return None, None


def med(xs):
    return statistics.median(xs) if xs else None


def group(recs, key):
    out = {}
    for r in recs:
        val = key(r)
        if val is None: continue
        v, _ = score(r)
        if v is None: continue
        g = out.setdefault(val, {"views": [], "ret": [], "eng": []})
        g["views"].append(v)
        a = r.get("analytics", {})
        if a.get("averageViewPercentage") is not None: g["ret"].append(a["averageViewPercentage"])
        last = r["snaps"][-1] if r.get("snaps") else None
        if last and last[1]: g["eng"].append((last[2] + last[3]) / last[1] * 100)
    return {k: {"n": len(g["views"]), "views": med(g["views"]), "ret": med(g["ret"]), "eng": med(g["eng"])} for k, g in out.items()}


def dur_band(r):
    s = r.get("features", {}).get("duration_s")
    return None if s is None else ("<=16s" if s <= 16 else "17-21s" if s <= 21 else "22s+")


def evaluate(exp, recs):
    arms = {a: [] for a in exp["arms"]}
    for r in recs:
        if r.get("features", {}).get("experiment") == exp["name"]:
            arm = str(r["features"].get(exp["variable"]))
            if arm in arms and score(r)[0] is not None:
                arms[arm].append(r)
    stats = {a: {"n": len(v), "views": med([score(r)[0] for r in v]),
                 "ret": med([r["analytics"]["averageViewPercentage"] for r in v if r.get("analytics", {}).get("averageViewPercentage") is not None])}
             for a, v in arms.items()}
    if all(s["n"] >= MIN_PER_ARM for s in stats.values()):
        a, b = exp["arms"]; sa, sb = stats[a], stats[b]
        for w, l in ((a, b), (b, a)):
            sw, sl = stats[w], stats[l]
            ret_ok = sw["ret"] is None or sl["ret"] is None or sw["ret"] >= sl["ret"] - 2
            if sl["views"] and sw["views"] >= sl["views"] * (1 + WIN_MARGIN) and ret_ok:
                return stats, w
        return stats, "no-difference"
    return stats, None


def cmd_insights(quiet=False):
    d = db(); link_published(d); save(PERF, d)
    recs = list(d["videos"].values())
    e = experiments()
    # run the experiment queue: conclude, then start the next one
    if e.get("active"):
        stats, result = evaluate(e["active"], recs)
        e["active"]["stats"] = stats
        if result:
            e["active"].update(result=result, ended=iso(now()))
            if result != "no-difference":
                e["defaults"][e["active"]["variable"]] = result
            e["done"].append(e["active"]); e["active"] = None
    if not e.get("active") and e.get("queue"):
        e["active"] = e["queue"].pop(0) | {"started": iso(now()), "assigned": 0}
    save(EXP, e)

    with_data = [r for r in recs if score(r)[0] is not None]
    by_hook = group(recs, lambda r: r.get("features", {}).get("hook_style"))
    by_cat = group(recs, lambda r: r.get("features", {}).get("category"))
    by_dur = group(recs, dur_band)
    ranked = sorted(with_data, key=lambda r: score(r)[0], reverse=True)

    def fmt(g):
        return "; ".join(f"{k}: med {v['views']:.0f} views (n={v['n']}" + (f", ret {v['ret']:.0f}%" if v['ret'] else "") + ")"
                         for k, v in sorted(g.items(), key=lambda kv: -(kv[1]['views'] or 0))) or "no data yet"
    conf = "LOW (fewer than 3 videos per group: treat as hints, not rules)" if len(with_data) < 9 else "medium"
    lines = [f"# Growth insights (auto-generated {now().astimezone(IST):%d %b %Y %H:%M} IST)",
             f"Videos with 24h/72h data: {len(with_data)}. Confidence: {conf}.", "",
             "## Patterns (views at 72h, else 24h)",
             f"- Hook style: {fmt(by_hook)}", f"- Category: {fmt(by_cat)}", f"- Duration: {fmt(by_dur)}", ""]
    if ranked:
        lines += ["## Best / worst", f"- Best: {ranked[0].get('title')} ({score(ranked[0])[0]} views at {score(ranked[0])[1]})",
                  f"- Worst: {ranked[-1].get('title')} ({score(ranked[-1])[0]} views at {score(ranked[-1])[1]})", ""]
    a = e.get("active")
    lines += ["## Experiment", (f"- Active: {a['name']} testing {a['variable']} = {' vs '.join(a['arms'])}; "
                                f"stats {json.dumps(a.get('stats', {}))}") if a else "- None active",
              f"- Applied winners (defaults): {json.dumps(e.get('defaults', {}))}",
              f"- Finished: " + ", ".join(f"{x['name']} -> {x['result']}" for x in e.get("done", [])) or "- Finished: none", ""]
    aud = d.get("audience", {})
    for k in ("countries", "demographics"):
        if aud.get(k):
            lines.append(f"- Audience {k} ({aud[k]['at'][:10]}): " + ", ".join(
                " ".join(str(x) for x in row.values()) for row in aud[k]["rows"][:6]))
    open(INSIGHTS, "w").write("\n".join(lines) + "\n")
    if not quiet:
        print("\n".join(lines[:14]))


def published_titles():
    out = []
    if os.path.exists(HIST):
        for h in open(HIST).read().splitlines():
            parts = [p.strip() for p in h.split("|")]
            if len(parts) >= 5 and parts[3].lower() != "topic": out.append(parts[3])
    for r in db()["videos"].values():
        if r.get("title"): out.append(r["title"])
    return sorted(set(out))


def cmd_brief():
    """The message from the Growth agent to Research, Script and Production for tomorrow's video."""
    cmd_insights(quiet=True)
    d = db(); e = experiments(); recs = list(d["videos"].values())
    by_hook = group(recs, lambda r: r.get("features", {}).get("hook_style"))
    by_cat = group(recs, lambda r: r.get("features", {}).get("category"))
    hook_rank = [k for k, _ in sorted(by_hook.items(), key=lambda kv: -(kv[1]["views"] or 0))]
    cat_rank = [k for k, _ in sorted(by_cat.items(), key=lambda kv: -(kv[1]["views"] or 0))]
    required = {}
    a = e.get("active")
    if a:
        # alternate arms so both get equal, comparable samples
        used = sum(1 for r in recs if r.get("features", {}).get("experiment") == a["name"])
        required = {"experiment": a["name"], a["variable"]: a["arms"][used % 2]}
    defaults = e.get("defaults", {})
    print(json.dumps({
        "research": {"prefer_categories": cat_rank[:3] or CATEGORIES[:3], "categories_allowed": CATEGORIES,
                     "markets": "US + India; prefer topics trending in both, searched in the last 3 days",
                     "avoid_topics": published_titles()[-40:]},
        "script": {"hook_candidates": 3, "hook_styles_ranked": hook_rank or ["question"],
                   "hook_styles_allowed": HOOK_STYLES, "rules": [
                       "hook = line 1, <=10 words, lands in the first 2 s, no intro/greeting",
                       "every line adds a new fact or twist; cut filler", "one surprising number with a credible source",
                       "end loops back to the hook + a natural question CTA in the caption", "no misleading claims"]},
        "production": {"length_scale": defaults.get("length_scale", 0.95), "target_seconds": "15-22"},
        "must_apply": {**{k: v for k, v in defaults.items() if k != "length_scale"}, **required},
    }, ensure_ascii=False))


def cmd_plan():
    d = db(); link_published(d); t = now(); today = t.astimezone(IST).date()
    weekly_due = today.weekday() == 6 and d["reports"].get("weekly") != today.isoformat()
    monthly_due = today.day == 1 and d["reports"].get("monthly") != today.isoformat()
    # per-video retention: once a week (Sunday), for our videos 3+ days old (Analytics data lags ~2-3 days)
    ids = [k for k, r in d["videos"].items() if r.get("published_at")
           and (t - parse(r["published_at"])).days >= 3
           and (t - parse(r.get("analytics", {}).get("at", "2000-01-01T00:00:00Z"))).days >= 6]
    q = None
    if ids and (weekly_due or monthly_due):
        q = {"ids": "channel==MINE", "startDate": "2017-01-01", "endDate": (today - dt.timedelta(days=1)).isoformat(),
             "dimensions": "video", "filters": "video==" + ",".join(ids[:50]),
             "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,likes,comments,shares"}
    aud = None
    if monthly_due:
        aud = {"ids": "channel==MINE", "startDate": (today - dt.timedelta(days=30)).isoformat(),
               "endDate": (today - dt.timedelta(days=1)).isoformat(), "dimensions": "country", "sort": "-views",
               "maxResults": "10", "metrics": "views,averageViewPercentage,subscribersGained"}
    save(PERF, d)
    print(json.dumps({"analytics_call": q, "countries_call": aud, "weekly_report": weekly_due, "monthly_review": monthly_due}))


def cmd_report(kind):
    cmd_insights(quiet=True)
    d = db(); e = experiments(); t = now(); days = 7 if kind == "weekly" else 30
    recs = [r for r in d["videos"].values() if r.get("snaps")]
    recent = [r for r in recs if r.get("published_at") and (t - parse(r["published_at"])).days < days]
    total_views = sum(r["snaps"][-1][1] for r in recs)

    def gain(r):
        old = [s for s in r["snaps"] if (t - parse(s[0])).days >= days]
        return r["snaps"][-1][1] - (old[-1][1] if old else 0)
    period_views = sum(gain(r) for r in recs)
    ranked = sorted(recent or recs, key=lambda r: r["snaps"][-1][1], reverse=True)
    body = [f"WonderToon AI / Mind Shadows: {kind} growth report ({t.astimezone(IST):%d %b %Y})", "",
            f"Channel: {period_views} views in the last {days} days across tracked videos; {total_views} lifetime on tracked videos.",
            f"Videos published in the period: {len(recent)}.", ""]
    if ranked:
        body += ["Best videos:"] + [f"- {r.get('title')}: {r['snaps'][-1][1]} views, {r['snaps'][-1][2]} likes, {r['snaps'][-1][3]} comments"
                                    + (f", {r['analytics']['averageViewPercentage']:.0f}% viewed" if r.get('analytics', {}).get('averageViewPercentage') else "")
                                    for r in ranked[:3]]
        body += ["Weakest videos:"] + [f"- {r.get('title')}: {r['snaps'][-1][1]} views" for r in ranked[max(3, len(ranked) - 2):]] + [""]
    body += ["What the agent learned and applied:"] + open(INSIGHTS).read().split("## Patterns")[1].split("## Best")[0].strip().splitlines() + [""]
    a = e.get("active")
    body += ["Experiments:", f"- Active: {a['name']} ({a['variable']}: {' vs '.join(a['arms'])})" if a else "- None active",
             f"- Winners applied to production: {json.dumps(e.get('defaults', {}))}", "",
             "Next week's strategy:",
             "- 1 Short a day at the daily run time; categories and hook styles follow the ranking above.",
             "- Keep the active experiment running until each arm has 3+ videos with 72h data.",
             "- Problems and failed calls are listed in the daily reports in Claude.", "",
             "Sent automatically by the Growth Intelligence Agent."]
    subject = f"{'Weekly growth report' if kind == 'weekly' else '30-day performance review'} | Mind Shadows | {t.astimezone(IST):%d %b %Y}"
    print(json.dumps({"subject": subject, "body": "\n".join(body)}, ensure_ascii=False))


def cmd_sent(kind):
    d = db(); d["reports"][kind] = now().astimezone(IST).date().isoformat(); save(PERF, d); print(f"{kind} report marked sent")


if __name__ == "__main__":
    a = sys.argv[1:]
    {"plan": lambda: cmd_plan(), "ingest-stats": lambda: cmd_ingest_stats(a[1]),
     "ingest-analytics": lambda: cmd_ingest_analytics(a[1], a[2] if len(a) > 2 else "videos"),
     "insights": lambda: cmd_insights(), "brief": lambda: cmd_brief(),
     "report": lambda: cmd_report(a[1]), "sent": lambda: cmd_sent(a[1])}[a[0]]()
