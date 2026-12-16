#!/usr/bin/env python3
"""Refresh public/data/snapshot.json, rosters/<espn_id>.json, results.json, fixtures.json and
nations_live.json from ESPN's public soccer feed (and the FIFA ranking as kept on Wikipedia).

Each club's squad is its own file (public/data/rosters/<espn_id>.json) so a club page fetches one
squad, not all 494. snapshot.json carries each club's last five results (`last`) and results.json
the register's results of the past eight days, both read from the ESPN schedule of played matches.

Run daily by .github/workflows/refresh.yml. The League of Ireland is not carried by ESPN, so
its table is read from the Wikipedia season table template and each club's next match from
TheSportsDB's free feed (key "123"); scripts/irl_static.json is the fallback when either is down.
No API key needed. Standard library only.
"""
import json, re, sys, time, datetime, pathlib, urllib.request, urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[1]
PUB = ROOT / "public" / "data"
BASE = "https://site.api.espn.com/apis"
ESPN_LEAGUES = ["eng.1", "eng.2", "esp.1", "ita.1", "ger.1", "ger.2", "fra.1", "ned.1", "sco.1", "swe.1", "den.1", "por.1", "bel.1", "tur.1", "aut.1", "gre.1", "nor.1", "usa.1", "mex.1", "bra.1", "arg.1", "sco.2", "eng.3", "esp.2", "ita.2", "fra.2"]
POS = {"Goalkeeper": "GK", "Defender": "DF", "Midfielder": "MF", "Forward": "FW", "Attacker": "FW"}
FIXTURE_DAYS = 45   # how far ahead fixtures.json looks: enough weekends for "a match near me"
RESULT_DAYS = 8     # how far back results.json looks: last weekend and the midweek before it
LAST_N = 5          # results kept per club in snapshot.json (the form strip)


def now_z():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def home_fixtures(tid, sched, checked):
    """Every upcoming home fixture for this club, within the horizon, from its ESPN schedule.
    Read from the home club only, so each match is listed once and always has a ground we can place."""
    out = []
    if not sched:
        return out
    limit = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=FIXTURE_DAYS)
    for ev in sched.get("events", []):
        comp = ev["competitions"][0]
        if comp["status"]["type"]["state"] != "pre":
            continue
        try:
            when = datetime.datetime.fromisoformat(ev["date"].replace("Z", "+00:00"))
        except ValueError:
            continue
        if when > limit:
            continue
        home = next(x for x in comp["competitors"] if x["homeAway"] == "home")
        away = next(x for x in comp["competitors"] if x["homeAway"] == "away")
        if home["team"]["id"] != tid:
            continue
        row = {"date": ev["date"], "home_id": tid, "away_id": away["team"]["id"],
               "home": home["team"]["displayName"], "away": away["team"]["displayName"],
               "comp": (ev.get("league") or {}).get("name"),
               "venue": (comp.get("venue") or {}).get("fullName"), "checked": checked}
        resale = resale_link(comp)
        if resale:
            row["resale"] = resale
        out.append(row)
    return out


def resale_link(comp):
    """ESPN carries a resale listing for some fixtures. It is a secondary market, not the club's
    box office, so near/ only falls back to it and labels it as resale. ESPN's own affiliate
    parameters are stripped: we pass the reader on, we don't earn from them."""
    for block in (comp.get("tickets") or []):
        for link in block.get("links", []):
            href = link.get("href") or ""
            if not href.startswith("https://"):
                continue
            clean = urllib.parse.urlsplit(href)
            kept = [(k, v) for k, v in urllib.parse.parse_qsl(clean.query)
                    if k.lower() not in ("wsuser", "utm_source", "utm_medium", "utm_campaign", "affiliate")]
            return urllib.parse.urlunsplit(clean._replace(query=urllib.parse.urlencode(kept)))
    return None


def played(tid, sched):
    """Completed matches from a club's ESPN schedule of played games (newest first), with scores."""
    out = []
    for ev in (sched or {}).get("events", []):
        comp = ev["competitions"][0]
        if comp["status"]["type"]["state"] != "post" or not comp["status"]["type"].get("completed", True):
            continue
        try:
            home = next(x for x in comp["competitors"] if x["homeAway"] == "home")
            away = next(x for x in comp["competitors"] if x["homeAway"] == "away")
            sc = lambda x: int((x.get("score") or {}).get("displayValue") if isinstance(x.get("score"), dict) else x.get("score"))
            hs, as_ = sc(home), sc(away)
        except (StopIteration, TypeError, ValueError):
            continue
        row = {"id": ev.get("id"), "date": ev["date"], "home_id": home["team"]["id"], "away_id": away["team"]["id"],
               "home": home["team"]["displayName"], "away": away["team"]["displayName"], "hs": hs, "as": as_,
               "comp": (ev.get("league") or {}).get("name")}
        if comp["status"]["type"].get("name") == "STATUS_FINAL_PEN" or "pen" in (comp["status"]["type"].get("detail") or "").lower():
            row["pens"] = True
        out.append(row)
    out.sort(key=lambda r: r["date"], reverse=True)
    return out


def form(tid, rows):
    """W/D/L from this club's side, newest first, for the last few results."""
    out = []
    for r in rows[:LAST_N]:
        mine, theirs = (r["hs"], r["as"]) if r["home_id"] == tid else (r["as"], r["hs"])
        out.append(dict(r, r="W" if mine > theirs else "L" if mine < theirs else "D"))
    return out


def write_results(res):
    """results.json: the register's results of the past RESULT_DAYS days, each match once."""
    floor = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=RESULT_DAYS)).strftime("%Y-%m-%dT%H:%MZ")
    seen, rows = set(), []
    for r in res:
        if r["date"] < floor or r["id"] in seen:
            continue
        seen.add(r["id"]); rows.append(r)
    rows.sort(key=lambda r: (r["date"], r["home"]), reverse=True)
    json.dump({"generated": now_z(), "days": RESULT_DAYS, "results": rows}, open(PUB / "results.json", "w"), ensure_ascii=False)
    print("results:", len(rows))


def write_roster(tid, pl):
    (PUB / "rosters").mkdir(exist_ok=True)
    json.dump(pl, open(PUB / "rosters" / f"{tid}.json", "w"), ensure_ascii=False)


def write_fixtures(fix):
    """fixtures.json: upcoming home fixtures for the register's clubs, each with the time we last read it."""
    floor = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=2)).strftime("%Y-%m-%dT%H:%MZ")
    fix = [f for f in fix if f["date"] >= floor]     # a hand-kept feed can go stale; don't carry old matches
    fix.sort(key=lambda f: (f["date"], f["home"]))
    json.dump({"generated": now_z(), "days": FIXTURE_DAYS, "fixtures": fix},
              open(PUB / "fixtures.json", "w"), ensure_ascii=False)
    print("fixtures:", len(fix))


# ---------- League of Ireland: Wikipedia table + TheSportsDB next matches ----------
TSDB = "https://www.thesportsdb.com/api/v1/json/123"
TSDB_TEAMS = {"2564": "133978", "615": "134043", "7588": "134792", "20297": "138033", "2712": "134354", "2559": "134618",
              "18968": "138034", "7587": "139307", "6741": "134331", "7601": "134093"}   # espn id -> TheSportsDB id
WIKI_UA = {"User-Agent": "footballclubwiki-bot/1.0 (https://footballclub.wiki)"}


def irl_table(names):
    """The Premier Division table from Template:<year> League of Ireland Premier Division table.
    Tries the current year, then the one before (the season runs February–November)."""
    year = datetime.datetime.now(datetime.timezone.utc).year
    for y in (year, year - 1):
        q = urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": 2, "redirects": 1, "prop": "revisions",
                                    "rvprop": "content", "rvslots": "main", "titles": f"Template:{y} League of Ireland Premier Division table"})
        try:
            with urllib.request.urlopen(urllib.request.Request("https://en.wikipedia.org/w/api.php?" + q, headers=WIKI_UA), timeout=30) as r:
                page = json.load(r)["query"]["pages"][0]
        except Exception as e:  # noqa: BLE001
            print("irl table unavailable:", e, file=sys.stderr); return None
        if page.get("missing"):
            continue
        t = page["revisions"][0]["slots"]["main"]["content"]
        order = re.search(r"\|\s*team_order\s*=\s*([^\n|]+)", t)
        if not order:
            continue
        codes = [c.strip() for c in order.group(1).split(",") if c.strip()]
        rows = []
        for i, code in enumerate(codes, 1):
            g = lambda k: re.search(r"\|\s*%s_%s\s*=\s*(-?\d+)" % (k, code), t)
            nm = re.search(r"\|\s*name_%s\s*=\s*(?:\[\[[^\]|]*\|)?([^\]\n|]+)" % code, t)
            if not (g("win") and g("draw") and g("loss")):
                continue
            w, d, l, gf, ga = (int(g(k).group(1)) if g(k) else 0 for k in ("win", "draw", "loss", "gf", "ga"))
            name = nm.group(1).strip() if nm else code
            tid = next((k for k, v in names.items() if v == name or v.replace("'", "’") == name.replace("'", "’")), None)
            rows.append({"id": tid, "name": name, "rank": i, "pts": str(3 * w + d), "p": str(w + d + l), "w": str(w), "d": str(d),
                         "l": str(l), "gd": ("+%d" % (gf - ga)) if gf - ga > 0 else str(gf - ga)})
        if len(rows) >= 8 and sum(1 for r in rows if r["id"]) >= 8:
            return rows, y
    return None


def irl_next(tid):
    """Next fixture for one club from TheSportsDB (free key returns the next event per team)."""
    sid = TSDB_TEAMS.get(tid)
    if not sid:
        return None
    d = get(f"{TSDB}/eventsnext.php?id={sid}", tries=2)
    ev = ((d or {}).get("events") or [None])[0]
    if not ev or not ev.get("dateEvent"):
        return None
    when = ev.get("strTimestamp") or (ev["dateEvent"] + "T" + (ev.get("strTime") or "19:45:00"))
    if not when.endswith("Z"):
        when = when + "Z"
    rev = {v: k for k, v in TSDB_TEAMS.items()}
    return {"date": when, "home": ev.get("strHomeTeam"), "away": ev.get("strAwayTeam"),
            "home_id": rev.get(ev.get("idHomeTeam")), "away_id": rev.get(ev.get("idAwayTeam")),
            "comp": ev.get("strLeague"), "venue": ev.get("strVenue")}


def irl(snap, fix, checked):
    """Fill snapshot.json for irl.1: live table and next matches where reachable, the static file otherwise."""
    static = {}
    irl_path = ROOT / "scripts" / "irl_static.json"
    if irl_path.exists():
        static = json.load(open(irl_path))
    names = {tid: c["name"] for tid, c in static.items()}
    got = irl_table(names)
    if got:
        rows, season = got
        snap["standings"]["irl.1"] = rows
        snap.setdefault("meta", {})["irl.1"] = {"table": "wikipedia", "season": season, "at": checked}
        print("irl table from Wikipedia,", season, len(rows), "rows")
    elif static:
        rows = []
        for tid, c in static.items():
            t = c["table"]
            rows.append({"id": tid, "name": c["name"], "rank": t["rank"], "pts": str(t["pts"]), "p": str(t["p"]),
                         "w": str(t["w"]), "d": str(t["d"]), "l": str(t["l"]), "gd": str(t["gd"])})
        snap["standings"]["irl.1"] = sorted(rows, key=lambda r: r["rank"])
        print("irl table from the static file", file=sys.stderr)
    live_next = 0
    for tid, c in static.items():
        n = irl_next(tid)
        if n:
            live_next += 1
            comps = [n["comp"]] if n.get("comp") else []
            prev = (snap["teams"].get(tid) or {}).get("competitions") or c.get("competitions", [])
            snap["teams"][tid] = {"competitions": comps or prev, "next": n}
            if n.get("home_id") == tid:
                fix.append(dict(n, checked=checked))
        else:
            old = snap["teams"].get(tid) or {}
            n = old.get("next") or c.get("next")
            if n and n.get("date", "") < checked[:10]:
                n = None    # a past match is not a next match
            snap["teams"][tid] = {"competitions": old.get("competitions") or c.get("competitions", []), "next": n}
        time.sleep(0.4)
    print("irl next matches live:", live_next, "of", len(static))


def irl_home_fixtures(checked):
    """League of Ireland is not on ESPN; its next matches come from the hand-kept file."""
    path = ROOT / "scripts" / "irl_static.json"
    if not path.exists():
        return []
    out = []
    for tid, c in json.load(open(path)).items():
        n = c.get("next")
        if n and n.get("home") == c["name"]:
            out.append({"date": n["date"], "home_id": tid, "away_id": None, "home": n["home"], "away": n["away"],
                        "comp": n.get("comp"), "venue": n.get("venue"), "checked": checked})
    return out


def fixtures_only():
    """Build fixtures.json on its own, leaving snapshot.json and rosters.json untouched."""
    clubs = json.load(open(PUB / "clubs.json"))["clubs"]
    fix = []
    for c in clubs:
        if c["league"] not in ESPN_LEAGUES:
            continue
        checked = now_z()
        fix += home_fixtures(c["espn_id"], get(f"{BASE}/site/v2/sports/soccer/all/teams/{c['espn_id']}/schedule?fixture=true"), checked)
        time.sleep(0.2)
    fix += irl_home_fixtures(now_z())
    write_fixtures(fix)


def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            print("retry", url, e, file=sys.stderr)
            time.sleep(3 * (i + 1))
    return None


RANK_ALIAS = {"USA": "United States", "IR Iran": "Iran", "Côte d'Ivoire": "Ivory Coast", "Korea Republic": "South Korea",
    "Bosnia and Herzegovina": "Bosnia-Herzegovina", "Cabo Verde": "Cape Verde", "China PR": "China", "The Gambia": "Gambia",
    "Korea DPR": "North Korea", "St Kitts and Nevis": "St. Kitts and Nevis", "Hong Kong, China": "Hong Kong", "St Lucia": "St. Lucia",
    "St Vincent and the Grenadines": "St. Vincent and the Grenadines", "São Tomé and Príncipe": "Sao Tome and Principe"}


def fifa_ranking():
    """The FIFA men's ranking as transcribed on Wikipedia (Module:SportsRankings/data/FIFA World Rankings)."""
    url = ("https://en.wikipedia.org/w/api.php?action=query&prop=revisions&rvprop=content&rvslots=main&format=json&formatversion=2"
           "&titles=Module:SportsRankings/data/FIFA_World_Rankings")
    req = urllib.request.Request(url, headers={"User-Agent": "footballclubwiki-bot/1.0 (https://footballclub.wiki)"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            lua = json.load(r)["query"]["pages"][0]["revisions"][0]["slots"]["main"]["content"]
    except Exception as e:  # noqa: BLE001
        print("ranking unavailable:", e, file=sys.stderr)
        return None
    m = re.search(r"data\.updated\s*=\s*\{[^}]*day\s*=\s*(\d+)[^}]*month\s*=\s*'(\w+)'[^}]*year\s*=\s*(\d+)", lua)
    updated = f"{m.group(1)} {m.group(2)} {m.group(3)}" if m else None
    rows = {}
    for name, rank, move, pts in re.findall(r'\{\s*"([^"]+)"\s*,\s*(\d+)\s*,\s*(-?\d+)\s*,\s*([\d.]+)\s*\}', lua):
        rows[RANK_ALIAS.get(name, name)] = [int(rank), int(move), float(pts)]
    return {"updated": updated, "rows": rows} if rows else None


def nations():
    """Next match and competitions for every national team in nations.json, plus the FIFA ranking."""
    path = PUB / "nations.json"
    if not path.exists():
        return
    old = json.load(open(PUB / "nations_live.json")) if (PUB / "nations_live.json").exists() else {}
    live = {"generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ranking": old.get("ranking"), "teams": dict(old.get("teams", {}))}
    rk = fifa_ranking()
    if rk:
        live["ranking"] = rk
    for n in json.load(open(path))["nations"]:
        tid = n["espn_id"]
        s = get(f"{BASE}/site/v2/sports/soccer/all/teams/{tid}/schedule?fixture=true")
        if s is None:
            continue
        comps, nxt = [], None
        for ev in s.get("events", []):
            lg = (ev.get("league") or {}).get("name")
            if lg and lg not in comps:
                comps.append(lg)
            comp = ev["competitions"][0]
            if nxt is None and comp["status"]["type"]["state"] == "pre":
                home = next(x for x in comp["competitors"] if x["homeAway"] == "home")
                away = next(x for x in comp["competitors"] if x["homeAway"] == "away")
                nxt = {"date": ev["date"], "home": home["team"]["displayName"], "away": away["team"]["displayName"],
                       "home_id": home["team"]["id"], "away_id": away["team"]["id"], "comp": lg,
                       "venue": (comp.get("venue") or {}).get("fullName")}
        live["teams"][tid] = {"competitions": comps, "next": nxt}
        time.sleep(0.2)
    json.dump(live, open(PUB / "nations_live.json", "w"), ensure_ascii=False)
    print("nations refreshed:", len(live["teams"]), "ranking:", (live.get("ranking") or {}).get("updated"))


def main():
    clubs = json.load(open(PUB / "clubs.json"))["clubs"]
    old_snap = json.load(open(PUB / "snapshot.json"))
    snap = {"generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "standings": dict(old_snap.get("standings", {})), "teams": dict(old_snap.get("teams", {}))}
    fix, res, rosters = [], [], 0

    for lg in ESPN_LEAGUES:
        d = get(f"{BASE}/v2/sports/soccer/{lg}/standings")
        if not d or "children" not in d:
            print("standings unavailable, keeping previous:", lg, file=sys.stderr)
            continue
        rows = []
        for ch in d["children"]:
            conf = (ch.get("name") or "").replace(" Conference", "").replace("Group ", "Zone ") if len(d["children"]) > 1 else None
            for e in ch["standings"]["entries"]:
                st = {s["name"]: s.get("displayValue") for s in e["stats"]}
                rows.append({"id": e["team"]["id"], "name": e["team"]["displayName"], "rank": int(st.get("rank") or 0),
                             "pts": st.get("points"), "p": st.get("gamesPlayed"), "w": st.get("wins"), "d": st.get("ties"),
                             "l": st.get("losses"), "gd": st.get("pointDifferential"), "conf": conf or None})
        snap["standings"][lg] = rows

    for c in clubs:
        if c["league"] not in ESPN_LEAGUES:
            continue
        tid = c["espn_id"]
        checked = now_z()
        s = get(f"{BASE}/site/v2/sports/soccer/all/teams/{tid}/schedule?fixture=true")
        fix += home_fixtures(tid, s, checked)
        if s is not None:
            comps, nxt = [], None
            for ev in s.get("events", []):
                lg = (ev.get("league") or {}).get("name")
                if lg and lg not in comps:
                    comps.append(lg)
                comp = ev["competitions"][0]
                if nxt is None and comp["status"]["type"]["state"] == "pre":
                    home = next(x for x in comp["competitors"] if x["homeAway"] == "home")
                    away = next(x for x in comp["competitors"] if x["homeAway"] == "away")
                    nxt = {"date": ev["date"], "home": home["team"]["displayName"], "away": away["team"]["displayName"],
                           "home_id": home["team"]["id"], "away_id": away["team"]["id"], "comp": lg,
                           "venue": (comp.get("venue") or {}).get("fullName")}
            snap["teams"][tid] = {"competitions": comps, "next": nxt}
        p = played(tid, get(f"{BASE}/site/v2/sports/soccer/all/teams/{tid}/schedule"))
        if p:
            res += p
            snap["teams"].setdefault(tid, {"competitions": [], "next": None})["last"] = form(tid, p)
        r = get(f"{BASE}/site/v2/sports/soccer/{c['league']}/teams/{tid}/roster")
        if r and r.get("athletes"):
            pl = []
            for a in r["athletes"]:
                m = re.search(r"/countries/500/([a-z]+)\.png", (a.get("flag") or {}).get("href", ""))
                pl.append({"id": a.get("id"), "no": int(a["jersey"]) if str(a.get("jersey", "")).isdigit() else None,
                           "name": a.get("displayName"), "pos": POS.get((a.get("position") or {}).get("name"), "—"),
                           "nat": a.get("citizenship"), "code": m.group(1) if m else None, "age": a.get("age")})
            write_roster(tid, pl); rosters += 1
        time.sleep(0.2)

    # League of Ireland: Wikipedia table + TheSportsDB next matches, static file as fallback
    irl(snap, fix, now_z())
    write_fixtures(fix)
    write_results(res)
    json.dump(snap, open(PUB / "snapshot.json", "w"), ensure_ascii=False)
    print("refreshed", snap["generated"], "teams:", len(snap["teams"]), "rosters written:", rosters)
    nations()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "fixtures":
        fixtures_only()
    else:
        main()
