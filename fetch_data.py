#!/usr/bin/env python3
"""
Prop consistency tracker - data fetcher.

Pulls every player's game log for the current season straight from each
league's own stats feed and writes compact JSON files to docs/data/ that
the website reads.

Sources
  NBA     cdn.nba.com            (NBA.com's official schedule + box score feed)
  NHL     api-web.nhle.com       (NHL.com's official game center API)
  NFL     nflverse-data          (weekly player stats built from the NFL's official game feed;
                                  NFL.com has no public stats API)
  Soccer  site.api.espn.com      (ESPN match box scores; the leagues themselves don't publish
                                  an open per-player match feed)

Only the Python standard library is used - no installs needed.
Already-processed games are cached in cache/ so each run only downloads new games.

Run:  python fetch_data.py            (all sports)
      python fetch_data.py nba nhl    (just some)
"""
import csv
import datetime as dt
import gzip
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(ROOT, "cache")
OUT_DIR = os.path.join(ROOT, "docs", "data")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
PAUSE = 0.25  # seconds between game downloads, to be polite to the servers


# ----------------------------------------------------------------- helpers
def get(url, headers=None, tries=3, text=False):
    h = {"User-Agent": UA, "Accept": "application/json, text/plain, */*",
         "Accept-Encoding": "gzip"}
    if headers:
        h.update(headers)
    err = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=40) as r:
                data = r.read()
                if r.headers.get("Content-Encoding") == "gzip" or data[:2] == b"\x1f\x8b":
                    data = gzip.decompress(data)
                body = data.decode("utf-8-sig")
                return body if text else json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
        except Exception as e:  # timeouts, bad JSON, etc.
            err = e
        time.sleep(1.5 * (i + 1))
    print(f"   ! failed: {url} ({err})", file=sys.stderr)
    return None


def load_cache(name, season):
    try:
        with open(os.path.join(CACHE_DIR, name + ".json")) as f:
            c = json.load(f)
        if c.get("season") == season:
            return c
    except Exception:
        pass
    return {"season": season, "games": {}}


def save_cache(name, c):
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(os.path.join(CACHE_DIR, name + ".json"), "w") as f:
        json.dump(c, f, separators=(",", ":"))


def num(v):
    try:
        f = float(v)
        return int(f) if f.is_integer() else round(f, 1)
    except (TypeError, ValueError):
        return 0


def clock_min(s):
    """'14:49' -> 14.8"""
    try:
        m, sec = str(s).split(":")[:2]
        return round(int(m) + int(sec) / 60, 1)
    except Exception:
        return 0


def iso_min(s):
    """NBA 'PT34M12.00S' -> 34.2"""
    try:
        s = s.replace("PT", "")
        m, rest = s.split("M")
        return round(int(m) + float(rest.replace("S", "") or 0) / 60, 1)
    except Exception:
        return 0


def write_output(sport, season, source, stats, rows, leagues=None):
    """rows: dicts with pid, name, team, pos, date, opp, s (stat dict), lg (optional)"""
    keys = [k for k, _ in stats]
    players = {}
    for r in sorted(rows, key=lambda r: r["date"]):
        p = players.setdefault(r["pid"], {"id": r["pid"], "n": r["name"], "t": r["team"],
                                          "p": r.get("pos", ""), "lg": [], "g": []})
        p["t"] = r["team"]            # most recent team wins (handles trades)
        if r.get("pos"):
            p["p"] = r["pos"]
        if r.get("lg") and r["lg"] not in p["lg"]:
            p["lg"].append(r["lg"])
        p["g"].append([r["date"], r["opp"]] + [num(r["s"].get(k, 0)) for k in keys])
    out = {
        "sport": sport,
        "season": season,
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": source,
        "stats": [{"k": k, "l": l} for k, l in stats],
        "leagues": leagues or {},
        "players": [p for p in players.values() if p["g"]],
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, sport + ".json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"   wrote {sport}.json: {len(out['players'])} players, {len(rows)} player-games")


def all_rows(cache):
    return [r for g in cache["games"].values() for r in g]


# ----------------------------------------------------------------- NBA
NBA_H = {"Referer": "https://www.nba.com/", "Origin": "https://www.nba.com"}
NBA_STATS = [("min", "Minutes"), ("pts", "Points"), ("reb", "Rebounds"), ("ast", "Assists"),
             ("fg3m", "3-pointers made"), ("stl", "Steals"), ("blk", "Blocks"), ("tov", "Turnovers"),
             ("fgm", "Field goals made"), ("fga", "Field goal attempts"), ("ftm", "Free throws made"),
             ("dd", "Double-double")]


def nba():
    sched = get("https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json", NBA_H)
    if not sched:
        raise RuntimeError("NBA schedule unavailable")
    ls = sched["leagueSchedule"]
    season = ls.get("seasonYear", "")
    cache = load_cache("nba", season)
    new = 0
    for day in ls.get("gameDates", []):
        for g in day.get("games", []):
            gid = g.get("gameId", "")
            # 002 regular season (incl. NBA Cup), 004 playoffs, 005 play-in
            if g.get("gameStatus") != 3 or gid[:3] not in ("002", "004", "005") or gid in cache["games"]:
                continue
            box = get(f"https://cdn.nba.com/static/json/liveData/boxscore/boxscore_{gid}.json", NBA_H)
            if not box or "game" not in box:
                continue
            gm = box["game"]
            date = (g.get("gameDateEst") or gm.get("gameEt") or gm.get("gameTimeUTC") or "")[:10]
            rows = []
            for side, other, home in (("homeTeam", "awayTeam", True), ("awayTeam", "homeTeam", False)):
                team, opp = gm.get(side, {}), gm.get(other, {})
                for pl in team.get("players", []):
                    st = pl.get("statistics", {}) or {}
                    mins = iso_min(st.get("minutes", ""))
                    if str(pl.get("played", "1")) != "1" or mins <= 0:
                        continue
                    big = [st.get(k) or 0 for k in ("points", "reboundsTotal", "assists", "steals", "blocks")]
                    rows.append({
                        "pid": str(pl.get("personId")), "name": pl.get("name", "?"),
                        "team": team.get("teamTricode", "?"), "pos": pl.get("position", ""),
                        "date": date, "opp": ("vs " if home else "@ ") + opp.get("teamTricode", "?"),
                        "s": {"min": mins, "pts": st.get("points"), "reb": st.get("reboundsTotal"),
                              "ast": st.get("assists"), "fg3m": st.get("threePointersMade"),
                              "stl": st.get("steals"), "blk": st.get("blocks"), "tov": st.get("turnovers"),
                              "fgm": st.get("fieldGoalsMade"), "fga": st.get("fieldGoalsAttempted"),
                              "ftm": st.get("freeThrowsMade"), "dd": int(sum(x >= 10 for x in big) >= 2)},
                    })
            cache["games"][gid] = rows
            new += 1
            time.sleep(PAUSE)
    save_cache("nba", cache)
    print(f"   {new} new NBA games")
    write_output("nba", season, "NBA.com official box scores (cdn.nba.com)", NBA_STATS, all_rows(cache))


# ----------------------------------------------------------------- NHL
NHL_STATS = [("g", "Goals"), ("a", "Assists"), ("pts", "Points"), ("sog", "Shots on goal"),
             ("hit", "Hits"), ("blk", "Blocked shots"), ("pim", "Penalty minutes"),
             ("toi", "Time on ice"), ("sv", "Saves"), ("ga", "Goals against"),
             ("ppg", "Power-play goals")]


def nhl():
    today = dt.date.today()
    y = today.year if today.month >= 7 else today.year - 1
    season = f"{y}{y + 1}"
    cache = load_cache("nhl", season)
    new = 0
    d = dt.date(y, 9, 28)
    while d <= today:
        wk = get(f"https://api-web.nhle.com/v1/schedule/{d.isoformat()}")
        d += dt.timedelta(days=7)
        if not wk:
            continue
        for day in wk.get("gameWeek", []):
            for g in day.get("games", []):
                gid = str(g.get("id"))
                if g.get("gameType") not in (2, 3) or g.get("gameState") not in ("OFF", "FINAL") \
                        or gid in cache["games"]:
                    continue
                box = get(f"https://api-web.nhle.com/v1/gamecenter/{gid}/boxscore")
                if not box or "playerByGameStats" not in box:
                    continue
                date = box.get("gameDate", day.get("date", ""))[:10]
                rows = []
                for side, other, home in (("homeTeam", "awayTeam", True), ("awayTeam", "homeTeam", False)):
                    team = box.get(side, {}).get("abbrev", "?")
                    opp = ("vs " if home else "@ ") + box.get(other, {}).get("abbrev", "?")
                    grp = box["playerByGameStats"].get(side, {})
                    for pl in grp.get("forwards", []) + grp.get("defense", []):
                        toi = clock_min(pl.get("toi"))
                        if toi <= 0:
                            continue
                        rows.append({"pid": str(pl.get("playerId")), "name": pl.get("name", {}).get("default", "?"),
                                     "team": team, "pos": pl.get("position", ""), "date": date, "opp": opp,
                                     "s": {"g": pl.get("goals"), "a": pl.get("assists"), "pts": pl.get("points"),
                                           "sog": pl.get("sog"), "hit": pl.get("hits"),
                                           "blk": pl.get("blockedShots"), "pim": pl.get("pim"), "toi": toi,
                                           "ppg": pl.get("powerPlayGoals")}})
                    for pl in grp.get("goalies", []):
                        toi = clock_min(pl.get("toi"))
                        if toi <= 0:
                            continue
                        rows.append({"pid": str(pl.get("playerId")), "name": pl.get("name", {}).get("default", "?"),
                                     "team": team, "pos": "G", "date": date, "opp": opp,
                                     "s": {"sv": pl.get("saves"), "ga": pl.get("goalsAgainst"), "toi": toi}})
                cache["games"][gid] = rows
                new += 1
                time.sleep(PAUSE)
    save_cache("nhl", cache)
    print(f"   {new} new NHL games")
    write_output("nhl", season, "NHL.com official game center (api-web.nhle.com)", NHL_STATS, all_rows(cache))


# ----------------------------------------------------------------- NFL
NFL_STATS = [("pass_yds", "Passing yards"), ("pass_td", "Passing TDs"), ("cmp", "Completions"),
             ("att", "Pass attempts"), ("int", "Interceptions thrown"), ("rush_yds", "Rushing yards"),
             ("car", "Rush attempts"), ("rush_td", "Rushing TDs"), ("rec", "Receptions"),
             ("rec_yds", "Receiving yards"), ("tgt", "Targets"), ("rec_td", "Receiving TDs"),
             ("fp", "Fantasy points (PPR)")]
NFL_COLS = {  # our key: possible column names (newer name first)
    "pass_yds": ["passing_yards"], "pass_td": ["passing_tds"], "cmp": ["completions"],
    "att": ["attempts"], "int": ["passing_interceptions", "interceptions"],
    "rush_yds": ["rushing_yards"], "car": ["carries"], "rush_td": ["rushing_tds"],
    "rec": ["receptions"], "rec_yds": ["receiving_yards"], "tgt": ["targets"], "rec_td": ["receiving_tds"], "fp": ["fantasy_points_ppr"],
}


def nfl():
    today = dt.date.today()
    season = today.year if today.month >= 6 else today.year - 1
    base = "https://github.com/nflverse/nflverse-data/releases/download"
    body = None
    for url in (f"{base}/stats_player/stats_player_week_{season}.csv",
                f"{base}/player_stats/player_stats_{season}.csv"):
        body = get(url, {"Accept": "text/csv,*/*"}, text=True)
        if body and "player" in body[:300]:
            print(f"   using {url}")
            break
        body = None
    if not body:
        raise RuntimeError(f"NFL {season} weekly stats file not found")
    rows = []
    for r in csv.DictReader(io.StringIO(body)):
        if r.get("season_type", "REG") not in ("REG", "POST"):
            continue
        pos = r.get("position", "")
        if pos not in ("QB", "RB", "WR", "TE", "FB"):
            continue
        s = {}
        for k, cols in NFL_COLS.items():
            for c in cols:
                if c in r and r[c] not in ("", "NA"):
                    s[k] = r[c]
                    break
        wk = int(num(r.get("week")))
        rows.append({"pid": r.get("player_id", ""),
                     "name": r.get("player_display_name") or r.get("player_name", "?"),
                     "team": r.get("team") or r.get("recent_team", "?"), "pos": pos,
                     "date": f"{season}-W{wk:02d}", "opp": "vs " + (r.get("opponent_team") or "?"), "s": s})
    write_output("nfl", str(season), "NFL official game data via nflverse (weekly player stats)", NFL_STATS, rows)


# ----------------------------------------------------------------- Soccer
SOCCER_LEAGUES = {"eng.1": "Premier League", "esp.1": "LaLiga", "ita.1": "Serie A",
                  "ger.1": "Bundesliga", "fra.1": "Ligue 1", "usa.1": "MLS",
                  "uefa.champions": "Champions League"}
SOCCER_STATS = [("g", "Goals"), ("a", "Assists"), ("sh", "Shots"), ("sot", "Shots on target"),
                ("fc", "Fouls committed"), ("sv", "Saves")]
SOCCER_ALIASES = {"g": ["totalGoals", "goals"], "a": ["goalAssists", "assists"],
                  "sh": ["totalShots", "shotsTotal", "shots"], "sot": ["shotsOnTarget"],
                  "fc": ["foulsCommitted", "fouls"], "sv": ["saves"]}


def soccer():
    today = dt.date.today()
    euro_start = dt.date(today.year if today.month >= 7 else today.year - 1, 7, 25)
    season = f"{euro_start.year}-{euro_start.year + 1}"
    cache = load_cache("soccer", season)
    scanned = cache.setdefault("scanned", {})
    espn = "https://site.api.espn.com/apis/site/v2/sports/soccer"
    seen_names = set()
    new = 0
    for lg, lg_name in SOCCER_LEAGUES.items():
        start = dt.date(today.year, 2, 1) if lg == "usa.1" and today.month >= 2 else euro_start
        if lg in scanned:
            start = max(start, dt.date.fromisoformat(scanned[lg]) - dt.timedelta(days=4))
        a = start
        while a <= today:
            b = min(a + dt.timedelta(days=9), today)
            sb = get(f"{espn}/{lg}/scoreboard?dates={a:%Y%m%d}-{b:%Y%m%d}&limit=300")
            a = b + dt.timedelta(days=1)
            for ev in (sb or {}).get("events", []):
                eid = f"{lg}:{ev.get('id')}"
                done = ev.get("status", {}).get("type", {}).get("completed")
                if not done or eid in cache["games"]:
                    continue
                sm = get(f"{espn}/{lg}/summary?event={ev.get('id')}")
                if not sm:
                    continue
                date = (ev.get("date") or "")[:10]
                rosters = sm.get("rosters", [])
                abbrs = [r.get("team", {}).get("abbreviation", "?") for r in rosters]
                rows = []
                for i, ro in enumerate(rosters):
                    opp = abbrs[1 - i] if len(abbrs) == 2 else "?"
                    home = ro.get("homeAway") == "home"
                    for pl in ro.get("roster", []):
                        sub = pl.get("subbedIn")
                        if isinstance(sub, dict):
                            sub = sub.get("didSub")
                        if not (pl.get("starter") or sub):
                            continue
                        raw = {st.get("name"): st.get("value") for st in pl.get("stats", []) or []}
                        if not raw:
                            continue
                        seen_names.update(k for k in raw if k)
                        s = {}
                        for k, names in SOCCER_ALIASES.items():
                            for n in names:
                                if n in raw:
                                    s[k] = raw[n]
                                    break
                        ath = pl.get("athlete", {})
                        pos = (pl.get("position") or {}).get("abbreviation", "")
                        rows.append({"pid": str(ath.get("id")), "name": ath.get("displayName", "?"),
                                     "team": abbrs[i] if i < len(abbrs) else "?", "pos": pos,
                                     "date": date, "opp": ("vs " if home else "@ ") + opp,
                                     "lg": lg, "s": s})
                cache["games"][eid] = rows
                new += 1
                time.sleep(PAUSE)
        scanned[lg] = today.isoformat()
    save_cache("soccer", cache)
    print(f"   {new} new soccer matches")
    if new and not any(k in seen_names for k in ("totalShots", "shotsTotal", "shots")):
        print(f"   ! shot stats not found; ESPN stat names seen: {sorted(seen_names)}", file=sys.stderr)
    write_output("soccer", season, "ESPN match box scores (site.api.espn.com)", SOCCER_STATS,
                 all_rows(cache), SOCCER_LEAGUES)


# ----------------------------------------------------------------- main
SPORTS = {"nba": nba, "nhl": nhl, "nfl": nfl, "soccer": soccer}

if __name__ == "__main__":
    picks = [a.lower() for a in sys.argv[1:]] or list(SPORTS)
    failed = []
    for name in picks:
        print(f"== {name.upper()}")
        try:
            SPORTS[name]()
        except Exception as e:  # one league failing never wipes the others
            failed.append(name)
            print(f"   ! {name} failed, keeping previous data: {e}", file=sys.stderr)
    if failed and len(failed) == len(picks):
        sys.exit(1)
