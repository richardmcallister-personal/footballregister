#!/usr/bin/env python3
"""Pre-render a page per club (public/club/<slug>/) and per nation (public/nation/<slug>/) and write
public/sitemap.xml.

The templates are public/club/index.html and public/nation/index.html. Each generated page is the
template with its <!--meta-->, <!--cover-->, <!--main--> and <!--page--> blocks filled in: a real
title, description, canonical and Open Graph tags, JSON-LD, the cover and a facts summary that
crawlers and link previews see without JavaScript, and `window.FCW_PAGE` so the page script knows
which club or nation it is. The script then takes over exactly as on /club/#c<id> did.

Slugs are stored in clubs.json / nations.json (`slug`) the first time this runs, so a renamed club
keeps its address. Run after editing clubs.json or nations.json, or after changing either template:

    python3 scripts/build_pages.py

Standard library only.
"""
import html, json, pathlib, re, sys, unicodedata

ROOT = pathlib.Path(__file__).resolve().parents[1]
PUB = ROOT / "public"
SITE = "https://footballclub.wiki"


def slugify(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace("&", "and")
    return re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", s))


def esc(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def fmt(n):
    return f"{n:,}" if isinstance(n, int) else esc(n)


def load_json(name):
    return json.load(open(PUB / "data" / name, encoding="utf-8"))


def save_json(name, data):
    """Write back in the file's own style (indented or compact), so the diff is only the new keys."""
    path = PUB / "data" / name
    indent = 1 if open(path, encoding="utf-8").read(200).startswith("{\n") else None
    json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=indent)
    if indent:
        open(path, "a", encoding="utf-8").write("\n")


def assign_slugs(items, key):
    """Give every item a slug if it has none. Existing slugs are never changed."""
    used = {it["slug"] for it in items if it.get("slug")}
    changed = False
    for it in items:
        if it.get("slug"):
            continue
        base = slugify(it[key]) or "club"
        s, n = base, 2
        while s in used:
            s = f"{base}-{n}"; n += 1
        it["slug"] = s; used.add(s); changed = True
    return changed


def fill(tpl, blocks):
    """Replace each <!--name-->…<!--/name--> block in the template with new content."""
    out = tpl
    for name, content in blocks.items():
        pat = re.compile(r"<!--%s-->.*?<!--/%s-->" % (name, name), re.S)
        assert pat.search(out), f"template has no <!--{name}--> block"
        out = pat.sub(lambda m: content, out, count=1)
    return out


def meta(title, desc, url, image, ld):
    return f"""<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website"><meta property="og:site_name" content="footballclub.wiki">
<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{url}"><meta property="og:image" content="{image}">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>"""


# ---------- clubs ----------
def club_honours(L, c):
    """Mirror of FCW.honours in annual.js, for the pre-rendered summary."""
    lg = L[c["league"]]
    p = []
    if c["league"] == "usa.1":
        if c.get("league_titles"): p.append(f"MLS Cup {c['league_titles']}")
        if c.get("supporters_shield"): p.append(f"Supporters’ Shield {c['supporters_shield']}")
        if c.get("cup_wins"): p.append(f"{c.get('cup_name')} {c['cup_wins']}")
        if c.get("ucl"): p.append(f"CONCACAF Champions Cup {c['ucl']}")
    elif lg.get("cont_long"):
        CL = lg["cont_long"]; lab = lg.get("titles_label") or "League"
        if c.get("league_titles"): p.append(f"{lab} {c['league_titles']}")
        if c.get("cup_wins"): p.append(f"{c.get('cup_name')} {c['cup_wins']}")
        if c.get("ucl"): p.append(f"{re.sub('^the ', '', CL[0])} {c['ucl']}")
        if c.get("uel"): p.append(f"{re.sub('^the ', '', CL[1])} {c['uel']}")
    else:
        lab = lg.get("titles_label") or "League"
        if c.get("league_titles"): p.append(f"{lab} {c['league_titles']}")
        if c.get("cup_wins"): p.append(f"{c.get('cup_name')} {c['cup_wins']}")
        if c.get("ucl"): p.append(f"European Cup {c['ucl']}")
        if c.get("uel"): p.append(f"Europa League {c['uel']}")
        if c.get("uecl"): p.append(f"Conference League {c['uecl']}")
    return " · ".join(p) if p else "No major honours yet"


def club_page(tpl, L, c):
    lg = L[c["league"]]
    url = f"{SITE}/club/{c['slug']}/"
    title = f"{c['name']} · footballclub.wiki"
    ground = f"{c.get('stadium')}" + (f" ({c['capacity']:,})" if c.get("capacity") else "")
    bits = [f"{c['name']}: {lg['name']} club from {c.get('city')}", f"founded {c['founded']}" if c.get("founded") else "",
            f"home ground {ground}" if c.get("stadium") else "", f"manager {c['manager']}" if c.get("manager") else ""]
    desc = ", ".join(b for b in bits if b) + f". Honours: {club_honours(L, c)}. League position, next match, squad and record across borders."
    image = f"{SITE}/img/grounds/{c['espn_id']}.jpg" if c.get("has_photo") else f"{SITE}/og-image.png"
    ld = {"@context": "https://schema.org", "@type": "SportsTeam", "name": c["name"], "sport": "Soccer", "url": url,
          "logo": f"{SITE}/img/crests/{c['espn_id']}.png", "memberOf": {"@type": "SportsOrganization", "name": lg["name"]}}
    if c.get("founded"): ld["foundingDate"] = str(c["founded"])
    if c.get("website"): ld["sameAs"] = [c["website"]]
    if c.get("manager"): ld["coach"] = {"@type": "Person", "name": c["manager"]}
    if c.get("stadium"):
        loc = {"@type": "StadiumOrArena", "name": c["stadium"]}
        if c.get("capacity"): loc["maximumAttendeeCapacity"] = c["capacity"]
        if c.get("city"): loc["address"] = {"@type": "PostalAddress", "addressLocality": c["city"], "addressCountry": lg.get("country")}
        if c.get("lat") is not None: loc["geo"] = {"@type": "GeoCoordinates", "latitude": c["lat"], "longitude": c["lon"]}
        ld["location"] = loc
    photo = c.get("has_photo")
    cover = f"""<section class="cover club-cover{'' if photo else ' bare'}" aria-label="{esc(c['name'])}">
    {f'<img class="ph" src="/img/grounds/{c["espn_id"]}.jpg" alt="{esc(c.get("stadium"))}">' if photo else ''}
    <div class="cv wrap"><span class="cc"><img src="/img/crests/{c['espn_id']}.png" alt=""></span>
      <div class="ct"><h1>{esc(c['name'])}</h1><p>{esc(lg['name'])} · Est. {c.get('founded') if c.get('founded') is not None else '—'} · {esc(c.get('stadium'))}, {esc(c.get('city'))}</p></div></div>
    {f'<a class="credit" href="{esc(c["stadium_credit"])}" target="_blank" rel="noopener">{esc(c.get("stadium"))} · Wikimedia</a>' if photo and c.get("stadium_credit") else ''}
  </section>"""
    row = lambda t, v: f"<div><dt>{t}</dt><dd>{v}</dd></div>" if v else ""
    main = f"""<article><div class="grid"><div class="top">
      <p class="honours"><b>Honours</b> {esc(club_honours(L, c))}</p>
      <dl class="facts">{row('Ground', esc(c.get('stadium')) + (', ' + fmt(c['capacity']) if c.get('capacity') else ''))}{row('Manager', esc(c.get('manager')))}{row('Captain', esc(c.get('captain')))}{row('Record scorer', (esc(c['record_scorer']) + (', ' + str(c['record_scorer_goals']) if c.get('record_scorer_goals') else '')) if c.get('record_scorer') else '')}{row('Most appearances', (esc(c['record_apps']) + (', ' + str(c['record_apps_count']) if c.get('record_apps_count') else '')) if c.get('record_apps') else '')}</dl>
      <noscript><p class="note">League position, next match and squad need JavaScript; the club’s facts above are the static entry.</p></noscript>
    </div></div></article>"""
    page = f"<script>window.FCW_PAGE={json.dumps({'t': 'c', 'id': c['espn_id'], 'slug': c['slug']})}</script>"
    return fill(tpl, {"meta": meta(title, desc, url, image, ld), "cover": cover, "main": main, "page": page}), url


# ---------- nations ----------
def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def nation_honours(n):
    p = []
    wc = n.get("wc") or {}
    if wc.get("titles"): p.append(f"World Cup {wc['titles']}")
    for k in ("reg", "reg2"):
        r = n.get(k)
        if r and r.get("titles"): p.append(f"{r['name']} {r['titles']}")
    return " · ".join(p) if p else "No major honours yet"


def nation_page(tpl, n):
    url = f"{SITE}/nation/{n['slug']}/"
    title = f"{n['name']} national football team · footballclub.wiki"
    wc = n.get("wc") or {}
    bits = [f"{n['name']} national team ({n.get('conf')})", f"FIFA ranking {ordinal(n['rank'])}" if n.get("rank") else "",
            f"{wc['apps']} World Cup appearances" if wc.get("apps") else "", f"coach {n['coach']}" if n.get("coach") and n["coach"] != "Vacant" else "",
            f"home ground {n['stadium']}" if n.get("stadium") and n.get("pin") == "stadium" else ""]
    desc = ", ".join(b for b in bits if b) + f". Honours: {nation_honours(n)}. Record, head-to-head, next match and current squad."
    image = f"{SITE}/img/grounds/{n['id']}.jpg" if n.get("has_photo") else f"{SITE}/img/flags/{n['id']}.png"
    ld = {"@context": "https://schema.org", "@type": "SportsTeam", "name": f"{n['name']} national football team", "sport": "Soccer", "url": url,
          "logo": f"{SITE}/img/flags/{n['id']}.png", "memberOf": {"@type": "SportsOrganization", "name": n.get("assoc") or n.get("conf")}}
    if n.get("coach") and n["coach"] != "Vacant": ld["coach"] = {"@type": "Person", "name": n["coach"]}
    if n.get("stadium") and n.get("pin") == "stadium":
        loc = {"@type": "StadiumOrArena", "name": n["stadium"]}
        if n.get("capacity"): loc["maximumAttendeeCapacity"] = n["capacity"]
        if n.get("lat") is not None: loc["geo"] = {"@type": "GeoCoordinates", "latitude": n["lat"], "longitude": n["lon"]}
        ld["location"] = loc
    photo = n.get("has_photo")
    ground = ("Various grounds, most often in " + ", ".join(n["venues"])) if n.get("venues") else (n.get("stadium") or "")
    line = " · ".join(b for b in [f"{n.get('conf')}" + (f" · {n['conf_long']}" if n.get("conf_long") else ""),
                                  f"FIFA ranking {ordinal(n['rank'])}" if n.get("rank") else "", ground if photo else ""] if b)
    cover = f"""<section class="cover nation-cover{'' if photo else ' bare'}" aria-label="{esc(n['name'])}">
    {f'<img class="ph" src="/img/grounds/{n["id"]}.jpg" alt="{esc(n.get("stadium"))}">' if photo else ''}
    <div class="cv wrap"><span class="cc flag"><img src="/img/flags/{n['id']}.png" alt=""><img class="ncrest" src="/img/national-crests/{slugify(n['name'])}.png" alt=""></span>
      <div class="ct"><h1>{esc(n['name'])}</h1><p>{esc(line)}</p></div></div>
    {f'<a class="credit" href="{esc(n["stadium_credit"])}" target="_blank" rel="noopener">{esc(n.get("stadium"))} · Wikimedia</a>' if photo and n.get("stadium_credit") else ''}
  </section>"""
    row = lambda t, v: f"<div><dt>{t}</dt><dd>{v}</dd></div>" if v else ""
    rec = n.get("record") or {}
    main = f"""<article><div class="grid"><div class="top">
      <p class="honours"><b>Honours</b> {esc(nation_honours(n))}</p>
      <dl class="facts">{row('FIFA ranking', ordinal(n['rank']) if n.get('rank') else '')}{row('Association', esc(n.get('assoc')))}{row('Coach', esc(n.get('coach')))}{row('Captain', esc(n.get('captain')))}{row('Most caps', (esc(n['most_caps']) + (', ' + str(n['most_caps_n']) if n.get('most_caps_n') else '')) if n.get('most_caps') else '')}{row('Top scorer', (esc(n['top_scorer']) + (', ' + str(n['top_scorer_n']) if n.get('top_scorer_n') else '')) if n.get('top_scorer') else '')}{row('Home ground', esc(ground))}{row('All-time record', f"P {rec['p']} W {rec['w']} D {rec['d']} L {rec['l']}" if rec.get('p') else '')}</dl>
      <noscript><p class="note">Next match, head-to-head and the squad need JavaScript; the facts above are the static entry.</p></noscript>
    </div></div></article>"""
    page = f"<script>window.FCW_PAGE={json.dumps({'t': 'n', 'id': n['id'], 'slug': n['slug']})}</script>"
    return fill(tpl, {"meta": meta(title, desc, url, image, ld), "cover": cover, "main": main, "page": page}), url


def write_page(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    path.write_text(content, encoding="utf-8")
    return True


def main():
    clubs = load_json("clubs.json"); nations = load_json("nations.json")
    if assign_slugs(clubs["clubs"], "name"): save_json("clubs.json", clubs)
    if assign_slugs(nations["nations"], "name"): save_json("nations.json", nations)
    ctpl = (PUB / "club" / "index.html").read_text(encoding="utf-8")
    ntpl = (PUB / "nation" / "index.html").read_text(encoding="utf-8")
    urls, written = [SITE + p for p in ("/", "/grounds/", "/nations/", "/worldcup/", "/near/", "/compare/")], 0
    keep = set()
    for c in clubs["clubs"]:
        page, url = club_page(ctpl, clubs["leagues"], c)
        written += write_page(PUB / "club" / c["slug"] / "index.html", page); urls.append(url); keep.add(c["slug"])
    for d in (PUB / "club").iterdir():   # a club renamed or removed: drop its old folder
        if d.is_dir() and d.name not in keep:
            print("stale:", d, file=sys.stderr)
    keep = set()
    for n in nations["nations"]:
        page, url = nation_page(ntpl, n)
        written += write_page(PUB / "nation" / n["slug"] / "index.html", page); urls.append(url); keep.add(n["slug"])
    for d in (PUB / "nation").iterdir():
        if d.is_dir() and d.name not in keep:
            print("stale:", d, file=sys.stderr)
    sm = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + \
         "".join(f"  <url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n"
    (PUB / "sitemap.xml").write_text(sm, encoding="utf-8")
    print(f"pages: {len(clubs['clubs'])} clubs, {len(nations['nations'])} nations ({written} written), sitemap: {len(urls)} urls")


if __name__ == "__main__":
    main()
