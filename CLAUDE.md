# footballclub.wiki

Static site: 494 clubs across twenty-seven leagues in Europe and the Americas, plus all 211 FIFA national teams.
Pages: Leagues (`index.html`), Club (`club/<slug>/`, one pre-rendered page per club), Grounds (`grounds/`), Nations (`nations/`, `#uefa` etc.),
Nation (`nation/<slug>/`, one per nation), Player (`player/`, `#c<club espn_id>-<name-slug>`), World Cup 2026 (`worldcup/`), A match near me (`near/`, `#<city-country>`) and Compare (`compare/`, `#c<id>-c<id>`),
sharing `annual.css` and `annual.js` (theme, data, live ESPN layer, maps, nation helpers, the near-me search,
the site footer and the masthead jump box — `FCW.installJump` adds the club/nation search to every page's header, so new pages need no markup for it; `/` focuses it).
See README.md for the file layout and data model. This file covers how the site is run and how to work on it.

## Where things live

- Repo (this folder): `~/Documents/Projects/footballclub.wiki`
  — GitHub `richardmcallister-personal/footballregister`, branch `main`. This is the only local clone.
- Design assets are **not** in the repo and currently sit in `~/Downloads`: `footballclub-wiki-logo/`
  (logo marks and lockups, light/dark, SVG + PNG) and the earlier single-file drafts
  `european-club-register_*.html`. Copy an asset into `public/` before referencing it.

## Club and nation pages (pre-rendered)

- Every club and nation has its own address: `/club/<slug>/` and `/nation/<slug>/`. The slug lives in
  `clubs.json` / `nations.json` (`slug`), set once by `scripts/build_pages.py` and never changed by it, so
  a renamed club keeps its address. The old `/club/#c<id>` and `/nation/#n<id>` links still work:
  `public/club/index.html` and `public/nation/index.html` are the templates, and when opened with a hash
  they `location.replace` to the slug page; with no or an unknown id they show a "Which club?" / "No club
  with that id" state.
- `python3 scripts/build_pages.py` fills each template's `<!--meta-->`, `<!--cover-->`, `<!--main-->` and
  `<!--page-->` blocks (title, description, canonical, Open Graph, JSON-LD `SportsTeam`, the cover and a
  static facts summary for crawlers and link previews, and `window.FCW_PAGE`) and writes
  `public/sitemap.xml` (711 URLs). **Run it after editing either template, `clubs.json` or `nations.json`**,
  and commit the generated folders. It reports stale folders (a removed or renamed club) but does not delete them.
- Links to clubs and nations go through `FCW.clubURL(c)` / `FCW.nationURL(n)`; never build `/club/#c…` by hand.
  Players: `FCW.playerURL(club, player)` → `/player/#c<club id>-<name slug>`; the player page reads the club's
  roster file and matches the nation's latest squad by name.

## Hosting and deploys

- Cloudflare **Worker** `footballregister` with Git builds (not a Pages project).
  - Build command: empty. Deploy command: `npx wrangler deploy`. Root directory: `/`. Production branch: `main`.
  - `wrangler.jsonc` publishes `./public` as static assets; nothing outside `public/` is served.
  - `public/_headers` sets caching (`/data/*` 5 min, `/img/*` 7 days) and is honoured by Workers.
- Live at https://footballclub.wiki and https://footballregister.richardmcallister.workers.dev.
- **Every push to `main` deploys**, usually within a minute.
- If a push doesn't produce a build: the Cloudflare ↔ GitHub connection has dropped. Fix in the
  Cloudflare dashboard → Workers & Pages → footballregister → Settings → Builds → Manage (the user
  re-authorizes; don't do it for them).

## Daily data refresh

- `.github/workflows/refresh.yml` runs `scripts/refresh.py` at 04:15 UTC (and on manual dispatch),
  then commits `public/data/snapshot.json`, `public/data/rosters/` (one file per club, with ESPN athlete
  ids), `public/data/results.json`, `public/data/fixtures.json` and `public/data/nations_live.json` as `footballclub-bot`.
  Repo Settings → Actions → Workflow permissions is "Read and write" so this push works.
- Results: `results.json` is every result in the register from the past 8 days (home and away clubs both in the
  register), read from each club's ESPN schedule of played matches; `snapshot.json` carries each club's last five
  as `teams[id].last` (`r` = W/D/L from that club's side). The Leagues page shows last week's results under the
  fixtures and the club page a form strip; `FCW.seasonOver(D, league)` (no club in the league waiting for a match)
  marks a table "Season complete".
- `fixtures.json` is every upcoming **home** fixture in the register for the next 45 days, read from the home
  club only so each match appears once with a ground we can place, and stamped with the time it was read
  (`checked`). `python3 scripts/refresh.py fixtures` rebuilds just that file. Each club carries an IANA `tz`
  in `clubs.json`, so `near/` can show kickoff in the ground's own time zone.
- **Ticket links.** `clubs.json` carries `tickets`: the club's own ticket page, held per club (398 of 494),
  found by reading each club's homepage navigation and checked by hand. A club with no clean page simply
  has no field and `near/` shows no link — never guess one. Where ESPN carries a resale listing for a
  fixture, `refresh.py` stores it on that fixture as `resale`, with the affiliate and `utm_*` parameters
  stripped; `near/` falls back to it and labels it **Resale** so it is never mistaken for the box office.
  Club websites come from Wikidata's official-website property (P856), which is more reliable than
  guessing domains — two earlier guesses had landed on merchandise sites.
- `refresh.py` is standard-library Python, no API key. It pulls standings, next fixtures and squads
  from ESPN's public soccer API; if a feed fails it keeps the previous data. It also writes
  `public/data/nations_live.json`: next match and competitions for every nation in `nations.json`
  (ESPN schedule by national-team id) and the FIFA ranking read from Wikipedia's
  `Module:SportsRankings/data/FIFA World Rankings` (updated there within a day of each FIFA release).
  Commit `nations_live.json` with the others in the workflow.
- Club pages carry an "Across borders" section from `public/data/europe/<espn_id>.json` (369 clubs): season-by-season
  continental ties, record by competition, most-faced opponents, opponents by country and a map of connected
  grounds. Built by `scripts/europe/` (wikitable.py → extract.py → assemble.py) from the English Wikipedia
  "<club> in European/international football" articles and club articles' European-record tables, fetched with
  `scripts/wikifetch_mac.py`; clubs with no table of their own get the meetings recorded on other register clubs'
  pages (`register_only`). Static research; rerun the three scripts to rebuild after a fetch.
- National-team facts (`nations.json`: honours, coach, captain, records, grounds, coordinates), squads
  (`nation_squads.json`, latest call-up from Wikipedia with `club_id` where the club is in the register),
  `h2h/<nation id>.json` (all-time head-to-head among FIFA members, computed from the martj42 international
  results dataset, one file per nation — `scripts/split_h2h.py` splits a rebuilt all-nations file) and
  `worldcup2026.json` are static research files; rebuild them by hand when needed.
- League of Ireland isn't on ESPN. `refresh.py` reads its table from Wikipedia's
  `Template:<year> League of Ireland Premier Division table` (the sports-table params, current year then the one
  before) and each club's next match from TheSportsDB's free feed (`eventsnext.php`, key `123`, ids in
  `TSDB_TEAMS`); `scripts/irl_static.json` is only the fallback and the name/id list. If a club is promoted into
  the division, add its ESPN id to the static file and its TheSportsDB id to the map.
- The page also calls ESPN live in the browser; the committed snapshot is the fallback and first paint.
- Run locally with `python3 scripts/refresh.py` — it rewrites the two data files, so don't commit
  them alongside unrelated changes unless intended.

## Installable app (PWA)

- `public/manifest.webmanifest` + `public/icons/` and `public/apple-touch-icon.png` (from logo mark A),
  iOS home-screen tags in `index.html`, and `public/sw.js` for offline use.
- `sw.js` caches the page shells, cdnjs libraries, Google Fonts CSS, the shared `data/*.json` files and all
  crests/ground photos; per-club pages, rosters and head-to-head files are cached as they are visited.
  Page and data are network-first, images stale-while-revalidate; ESPN and map tiles aren't cached.
- **Bump `VERSION` in `sw.js` whenever a library URL/version in `index.html` changes** (and update
  `LIB_URLS` to match), or installed copies keep the old library. Content edits need no bump.
- Offline, the tables and club entries work from the cached snapshot; map tiles can't load.
- When `annual.css` or `annual.js` changes, bump the `?v=` stamp on their tags in every HTML file.
- Layout is width-driven, one threshold: two panes (table/map + selected entry, club entry + side) from
  600px wide when the viewport is also 500px tall — `@media (max-width:599px),(max-height:499px)` is the
  one-column rule. Asides are fluid (`clamp(260px,40%,380px)`), tables and side panels size themselves
  with `@container` queries. No device-specific breakpoints (this is what makes iPhone Duo, iPad and
  phone-landscape all fall out of the same rule); density rules (chips strip, cover) stay at 900px.
- `_headers` serves `sw.js` with `no-cache` so updates reach users on their next visit.

## Working rules

- `git pull` before editing — the bot commits to `main` every day.
- Show the diff and get approval before committing. Commit and push to `main` only when asked.
- After pushing, confirm the deploy: fetch the changed page/file on https://footballclub.wiki and
  check the status and content.
- Preview locally with `python3 -m http.server -d public 8000`.
- Club facts (founded, capacity, honours, manager, captain, records, links) are in
  `public/data/clubs.json`. Photos are Wikimedia Commons with credit links; keep the credits.
- `gh` is logged in as `richardmcallister-personal`. Chrome is signed in to Cloudflare if the
  dashboard is needed.
