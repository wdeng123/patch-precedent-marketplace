#!/usr/bin/env python3
"""Patch Precedent search and evidence over the public corpus.

Standard library only. Downloads the corpus (about 40 MB, once) from the Patch Precedent website,
keeps it in a cache folder, searches every single change from every Steam announcement in it, and
gathers the record for the changes you pick: thumbs on the announcement, monthly reviews before and
after, concurrent players, comments that mention the change (with links), other announcements in the
same window, and later changes that may have walked it back.

    python3 precedent.py info
    python3 precedent.py search --text "Require players to link a PlayStation Network account" \
        --terms "PSN,account linking,required" --directions restrict --tags "Online Co-Op,Shooter" --out search.json
    python3 precedent.py evidence --picks picks.json --terms "PSN,account" --out evidence.json

picks.json: [{"gid": "<announcement gid from search.json>", "change_ids": [123, 456]}, ...]
"""
import argparse
import json
import math
import os
import re
import sys
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

DATA_URL = os.environ.get("PATCH_PRECEDENT_DATA", "https://wdeng123.github.io/patch-precedent/data/")
CACHE = os.environ.get("PATCH_PRECEDENT_CACHE", os.path.join(os.path.expanduser("~"), ".cache", "patch-precedent"))
CORE = ["meta.json", "games.json", "updates.json", "changes.json", "months.json", "players.json"]
K1, B, DAY = 1.2, 0.75, 86400

STOP = set(("a an the and or of to in on for with without by from at as is are was were be been being "
            "this that these those it its into than then there their they them we our you your he she his her "
            "will would can could should may might must not no yes do does did done has have had having "
            "also only just so very more most less least much many some any all each every other such same own "
            "when while where which who whom whose what why how about above after again against before below between "
            "during over under until up down out off once here further both few nor too s t don now i me my "
            "update updates patch patches version notes note fixed fix fixes issue issues bug bugs game players player").split())
SUFFIXES = [("ies", "y"), ("sses", "ss"), ("ness", ""), ("ments", "ment"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")]
WORD = re.compile(r"[a-z0-9][a-z0-9'+\-]*")


def stem(w):
    if len(w) <= 4 or w.isdigit():
        return w
    for suf, rep in SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            base = w[: -len(suf)] + rep
            if suf in ("ing", "ed") and len(base) >= 2 and base[-1] == base[-2] and base[-1] not in "ls":
                base = base[:-1]
            return base
    return w


def tokens(text, keep_stop=False):
    out = []
    for w in WORD.findall(str(text or "").lower().replace("’", "'")):
        w = w.strip("'-+")
        if not w or (not keep_stop and w in STOP):
            continue
        out.append(stem(w))
    return out


GENERIC = set(tokens("increased decreased reduced added removed adjusted changed improved attack attacks damage "
                     "time range speed weapon weapons following some certain player players enemy enemies effect effects recovery skill skills "
                     "value values amount type types normal issue game general balance adjustment adjustments change changes pvp exclusive "
                     "equipment upward downward misc other improvement improvements note notes system systems"))
COMMENT_GENERIC = set(tokens("like keep play playing get make want need think good bad time even still really people "
                             "thing things way going one also now new just know see say said would could should alway always heard fans due"))
NAME_RE = re.compile(r"(?:\b[A-Z][\w'’\-]+(?:\s+(?:of|the|and|de|du|la|von|to)\s+[A-Z][\w'’\-]+|\s+[A-Z][\w'’\-]+)*)|\b[A-Z]{2,}\b")
VERBS = set("Increased Decreased Reduced Added Removed Adjusted Changed Improved Fixed The A An This These Players Player We It In On For When If All Some Now New".split())
WALKBACK_RE = re.compile(r"\b(?:revert\w*|roll(?:ed|ing)? back|rollback|restor\w+|undo\w*|undid|no longer|remov\w*|reduc\w*|lower\w*|optional|toggle|again|returned?|back to)\b", re.I)
FEEDBACK_RE = re.compile(r"\b(?:based on (?:your |community |player )?feedback|we(?:'|’| ha)ve heard|we heard you|you asked|thanks to your feedback|listening to|after reading|community feedback|player feedback)\b", re.I)


# ------------------------------------------------------------------ data
def fetch(name, quiet=False):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, name)
    if not os.path.exists(path):
        if not quiet:
            print(f"downloading {name} …", file=sys.stderr)
        req = urllib.request.Request(DATA_URL + name, headers={"User-Agent": "patch-precedent-skill"})
        with urllib.request.urlopen(req, timeout=120) as r, open(path + ".part", "wb") as f:
            f.write(r.read())
        os.replace(path + ".part", path)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class Corpus:
    def __init__(self):
        meta = fetch("meta.json")
        stamp = os.path.join(CACHE, "built.txt")
        built = str(meta.get("built"))
        if os.path.exists(stamp) and open(stamp).read().strip() != built:  # a newer corpus was published
            for n in os.listdir(CACHE):
                if n.endswith(".json"):
                    os.remove(os.path.join(CACHE, n))
            meta = fetch("meta.json")
        open(stamp, "w").write(built)
        self.meta = meta
        games = fetch("games.json")
        ups = fetch("updates.json")
        self.ch = fetch("changes.json")
        self.months = fetch("months.json")
        self.players = fetch("players.json")
        col = {c: i for i, c in enumerate(ups["cols"])}
        hnames = self.ch["handling"]
        self.U = [dict(gid=r[col["gid"]], appid=r[col["appid"]], date=r[col["date"]], ts=r[col["ts"]], title=r[col["title"]],
                       type=r[col["type"]], up=r[col["up"]] or 0, down=r[col["down"]] or 0, comments=r[col["comments"]],
                       topic=r[col["topic"]], handling=[h for i, h in enumerate(hnames) if r[col["handling"]] & (1 << i)])
                  for r in ups["rows"]]
        self.by_gid = {u["gid"]: i for i, u in enumerate(self.U)}
        self.G = {g["appid"]: g for g in games}
        rows = self.ch["rows"]
        self.N = len(rows)
        self.doc_len = [0] * self.N
        self.post = defaultdict(list)
        df = defaultdict(int)
        self.by_app = defaultdict(list)
        for i, r in enumerate(rows):
            toks = tokens(r[2]) + tokens(self.ch["heads"][r[1]])[:10]
            self.doc_len[i] = len(toks)
            tf = defaultdict(int)
            for t in toks:
                tf[t] += 1
            for t, f in tf.items():
                self.post[t].append((i, f))
                df[t] += 1
            self.by_app[self.U[r[0]]["appid"]].append(i)
        self.avgdl = sum(self.doc_len) / max(self.N, 1)
        self.idf = {t: math.log(1 + (self.N - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        self._game_df = {}

    def change(self, i):
        r = self.ch["rows"][i]
        u = self.U[r[0]]
        return dict(id=i, gid=u["gid"], appid=u["appid"], date=u["date"], heading=self.ch["heads"][r[1]], text=r[2],
                    kinds=[k for j, k in enumerate(self.ch["kinds"]) if r[3] & (1 << j)],
                    direction=self.ch["dirs"][r[4] - 1] if r[4] else None, is_fix=bool(r[5] & 1), is_planned=bool(r[5] & 2))

    def similarity(self, appid, profile):
        if not profile:
            return None
        g = self.G.get(appid)
        if not g or not g.get("tags"):
            return None
        gt = {k.lower(): v for k, v in g["tags"].items()}
        pt = {str(t).lower(): 1 - 0.04 * i for i, t in enumerate(profile)}
        dot = sum(w * gt.get(t, 0) for t, w in pt.items())
        na = sum(w * w for w in pt.values())
        nb = sum(v * v for v in gt.values())
        return round(dot / math.sqrt(na * nb), 3) if na and nb else 0.0

    # -------------------------------------------------------------- search
    def search(self, text, terms=(), kinds=(), directions=(), tags=(), limit=25, max_per_game=3, threshold=0.45):
        qtoks = tokens(text)
        for t in terms:
            qtoks += tokens(t)
        phrases = [t.lower() for t in terms if " " in t.strip()]
        kb = sum(1 << self.ch["kinds"].index(k) for k in kinds if k in self.ch["kinds"])
        dirs = {self.ch["dirs"].index(d) + 1 for d in directions if d in self.ch["dirs"]}
        raw = defaultdict(float)
        for t in set(qtoks):
            idf = self.idf.get(t)
            if not idf:
                continue
            for i, f in self.post[t]:
                dl = self.doc_len[i]
                raw[i] += idf * f * (K1 + 1) / (f + K1 * (1 - B + B * dl / self.avgdl))
        if not raw:
            return []
        top = max(raw.values())
        scored = []
        rows = self.ch["rows"]
        for i, s in raw.items():
            r = rows[i]
            sc = s / top
            low = r[2].lower()
            sc += min(0.4, 0.2 * sum(1 for p in phrases if p in low))
            if kb and (kb & r[3]):
                sc += 0.25
            if dirs and r[4] in dirs:
                sc += 0.15
            if r[5] & 1:
                sc *= 0.3
            if r[5] & 2:
                sc *= 0.8
            scored.append((sc, i))
        scored.sort(reverse=True)
        by_u = defaultdict(list)
        for sc, i in scored[:4000]:
            by_u[rows[i][0]].append((sc, i))
        precs = []
        for ui, hits in by_u.items():
            best = hits[0][0]
            keep = [h for h in hits if h[0] >= 0.6 * best][:4]
            u = self.U[ui]
            sim = self.similarity(u["appid"], tags)
            precs.append(dict(gid=u["gid"], appid=u["appid"], game=self.G[u["appid"]]["name"], title=u["title"], date=u["date"],
                              event_type=u["type"], score=round(best + 0.05 * min(3, len(keep) - 1), 3), game_similarity=sim,
                              group="all" if sim is None else ("similar_games" if sim >= threshold else "other_games"),
                              url=f"https://store.steampowered.com/news/app/{u['appid']}/view/{u['gid']}",
                              matched=[dict(self.change(i), score=round(sc, 3)) for sc, i in keep]))
        precs.sort(key=lambda p: -p["score"])
        seen, out = defaultdict(int), []
        for p in precs:
            if seen[p["appid"]] >= max_per_game:
                continue
            seen[p["appid"]] += 1
            out.append(p)
            if len(out) >= limit:
                break
        return out

    # -------------------------------------------------------------- evidence
    def review_window(self, appid, day):
        rows = self.months.get(str(appid)) or self.months.get(appid)
        if not rows:
            return None
        m = {r[0]: (r[1], r[2]) for r in rows}

        def shift(ym, k):
            y, mo = int(ym[:4]), int(ym[5:7]) + k
            while mo > 12:
                y, mo = y + 1, mo - 12
            while mo < 1:
                y, mo = y - 1, mo + 12
            return f"{y}-{mo:02d}"

        ym = day[:7]
        bm, am = shift(ym, -1), (ym if int(day[8:10]) <= 10 else shift(ym, 1))

        def stat(k):
            up, down = m.get(k, (0, 0))
            n = up + down
            return dict(month=k, up=up, down=down, n=n, positive=round(up / n, 4) if n else None)

        b, a = stat(bm), stat(am)
        out = dict(before=b, after=a, series=[[shift(ym, k), *m.get(shift(ym, k), (0, 0))] for k in range(-6, 7)],
                   note="monthly counts; anything else in those months is mixed in")
        if b["positive"] is not None and a["positive"] is not None:
            out["delta_positive_pts"] = round(100 * (a["positive"] - b["positive"]), 1)
        if b["n"] and a["n"]:
            out["volume_ratio"] = round(a["n"] / b["n"], 2)
        return out

    def player_window(self, appid, day):
        rows = self.players.get(str(appid)) or self.players.get(appid)
        if not rows:
            return None
        pts = {r[0]: r[1] for r in rows}
        d0 = date.fromisoformat(day)

        def mean(lo, hi):
            v = [pts[(d0 + timedelta(days=k)).isoformat()] for k in range(lo, hi + 1) if (d0 + timedelta(days=k)).isoformat() in pts]
            return round(sum(v) / len(v)) if v else None

        b, a, later = mean(-14, -1), mean(0, 13), mean(28, 56)
        out = dict(before_14d=b, after_14d=a, days_28_56=later)
        if b:
            if a is not None:
                out["after_change_pct"] = round(100 * (a - b) / b, 1)
            if later is not None:
                out["later_change_pct"] = round(100 * (later - b) / b, 1)
        return out

    def distinctive(self, text, k):
        toks = sorted({t for t in tokens(text) if len(t) > 2}, key=lambda t: -self.idf.get(t, 0))
        return toks[:k]

    def game_df(self, appid):
        if appid not in self._game_df:
            df = defaultdict(int)
            lst = self.by_app.get(appid, [])
            for i in lst:
                r = self.ch["rows"][i]
                for t in set(tokens(r[2]) + tokens(self.ch["heads"][r[1]])):
                    df[t] += 1
            self._game_df[appid] = (df, max(len(lst), 1))
        return self._game_df[appid]

    def walkbacks(self, u, matched):
        def names_in(text):
            out = set()
            for mt in NAME_RE.finditer(str(text or "")):
                words = [w for w in mt.group(0).split() if w not in VERBS]
                for t in tokens(" ".join(words)):
                    if t not in GENERIC and len(t) > 2:
                        out.add(t)
            return out

        names, keys = set(), set()
        for c in matched:
            names |= names_in(c["text"]) | names_in((c["heading"] or "").split(">")[-1])
            keys |= {t for t in self.distinctive(c["text"], 8) if t not in GENERIC}
        df, n = self.game_df(u["appid"])
        names = {t for t in names if df.get(t, 0) / n <= 0.02}
        keys = {t for t in keys if df.get(t, 0) / n <= 0.05}
        if not names and not keys:
            return []
        t0, out = u["ts"] or 0, []
        for i in self.by_app.get(u["appid"], []):
            r = self.ch["rows"][i]
            v = self.U[r[0]]
            if not v["ts"] or v["ts"] <= t0 or v["ts"] > t0 + 540 * DAY or (r[5] & 1):
                continue
            ctoks = set(tokens(r[2]) + tokens(self.ch["heads"][r[1]]))
            name_hit = [t for t in names if t in ctoks]
            overlap = {t for t in keys if t in ctoks} | set(name_hit)
            if not name_hit or len(overlap) < 2:
                continue
            wb = bool(WALKBACK_RE.search(r[2])) or r[4] in (2, 4, 6)
            fb = bool(FEEDBACK_RE.search(r[2]))
            if not (wb or fb):
                continue
            out.append(dict(date=v["date"], days_later=round((v["ts"] - t0) / DAY), text=r[2][:400], heading=self.ch["heads"][r[1]],
                            update_title=v["title"], url=f"https://store.steampowered.com/news/app/{v['appid']}/view/{v['gid']}",
                            overlap=sorted(overlap), reads_like_reversal=wb, cites_feedback=fb,
                            score=len(overlap) + int(wb) + int(fb)))
        out.sort(key=lambda w: (-w["score"], w["days_later"]))
        return out[:5]

    def comments(self, u, keys, limit):
        if not u["topic"]:
            return dict(available=False, reason="no comment thread")
        if str(u["appid"]) not in set(self.meta.get("comment_files", [])):
            return dict(available=False, reason="comments not collected for this game (Steam content check or not downloaded)",
                        comment_total=u["comments"])
        threads = fetch(f"c_{u['appid']}.json")
        rows = threads.get(u["topic"])
        if not rows:
            return dict(available=False, reason="not collected", comment_total=u["comments"])
        keys = set(keys)
        hits, early = [], 0
        for pos, ts, cid, text in rows:
            if ts and u["ts"] and ts - u["ts"] <= 3 * DAY:
                early += 1
            toks = set(tokens(text))
            m = sorted(k for k in keys if k in toks)
            if m:
                hits.append(dict(id=cid, pos=pos, date=datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d") if ts else None,
                                 text=text, matched=m,
                                 url=f"https://steamcommunity.com/app/{u['appid']}/eventcomments/{u['topic']}/?ctp={pos // 15 + 1}#c{cid}"))
        return dict(available=True, comment_total=u["comments"], fetched=len(rows), fetched_within_3_days=early,
                    mentioning=len(hits), key_terms=sorted(keys), comments=hits[:limit],
                    note="earliest comments, oldest first; most react to reading the notes, not to playing")

    def evidence(self, picks, terms=(), comment_limit=40):
        out = []
        for p in picks:
            ui = self.by_gid.get(str(p["gid"]))
            if ui is None:
                continue
            u = self.U[ui]
            g = self.G.get(u["appid"], {})
            matched = [self.change(int(i)) for i in p.get("change_ids", [])]
            key = set()
            for t in terms:
                key |= set(tokens(t))
            for c in matched:
                key |= set(self.distinctive(c["text"], 5))
            key -= COMMENT_GENERIC
            share = round(u["down"] / (u["up"] + u["down"]), 4) if u["up"] + u["down"] else None
            median = g.get("median_down")
            same = [dict(date=v["date"], title=v["title"], type=v["type"], url=f"https://store.steampowered.com/news/app/{v['appid']}/view/{v['gid']}")
                    for v in self.U if v["appid"] == u["appid"] and v["gid"] != u["gid"] and v["ts"] and u["ts"]
                    and u["ts"] - 14 * DAY <= v["ts"] <= u["ts"] + 30 * DAY]
            out.append(dict(gid=u["gid"], appid=u["appid"], game=g.get("name"), title=u["title"], date=u["date"], event_type=u["type"],
                            url=f"https://store.steampowered.com/news/app/{u['appid']}/view/{u['gid']}",
                            game_tags=list((g.get("tags") or {}).keys())[:8],
                            matched=[dict(id=c["id"], heading=c["heading"], text=c["text"], kinds=c["kinds"], direction=c["direction"]) for c in matched],
                            handling_in_announcement=u["handling"],
                            announcement_votes=dict(up=u["up"], down=u["down"], down_share=share, game_median_down_share=median,
                                                    vs_game_median=round(share / median, 2) if share and median else None),
                            reviews=self.review_window(u["appid"], u["date"]), players=self.player_window(u["appid"], u["date"]),
                            comments=self.comments(u, key, comment_limit),
                            same_window_events=sorted(same, key=lambda e: e["date"]),
                            possible_walkbacks=self.walkbacks(u, matched)))
        return out


def split(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def emit(obj, out):
    text = json.dumps(obj, ensure_ascii=False, indent=1)
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"wrote {out}", file=sys.stderr)
    else:
        print(text)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info", help="what the corpus holds")
    s = sub.add_parser("search", help="find candidate precedents")
    s.add_argument("--text", required=True, help="the planned change, in English")
    s.add_argument("--terms", default="", help="comma-separated words patch notes would use")
    s.add_argument("--kinds", default="", help="balance, difficulty, economy, monetization, progression, online, ui_ux, technical, modding, social, content, presentation, narrative")
    s.add_argument("--directions", default="", help="restrict, loosen, add, remove, rework, revert")
    s.add_argument("--tags", default="", help="Steam tags of the developer's game, most important first")
    s.add_argument("--limit", type=int, default=25)
    s.add_argument("--max-per-game", type=int, default=3)
    s.add_argument("--out")
    e = sub.add_parser("evidence", help="gather the record for chosen precedents")
    e.add_argument("--picks", required=True, help='JSON file: [{"gid": "...", "change_ids": [1, 2]}]')
    e.add_argument("--terms", default="", help="comma-separated words to find in comments")
    e.add_argument("--comment-limit", type=int, default=40)
    e.add_argument("--out")
    a = ap.parse_args()
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if a.cmd == "info":
        meta = fetch("meta.json")
        games = fetch("games.json")
        emit(dict(corpus={k: meta.get(k) for k in ("built", "games", "updates", "changes", "comments_shipped")},
                  games=[dict(appid=g["appid"], name=g["name"], tags=list((g.get("tags") or {}).keys())[:8]) for g in games],
                  data_url=DATA_URL, cache=CACHE), None)
        return
    c = Corpus()
    if a.cmd == "search":
        res = c.search(a.text, split(a.terms), split(a.kinds), split(a.directions), split(a.tags), a.limit, a.max_per_game)
        emit(dict(query=dict(text=a.text, terms=split(a.terms), kinds=split(a.kinds), directions=split(a.directions), tags=split(a.tags)),
                  corpus={k: c.meta.get(k) for k in ("built", "games", "updates", "changes", "comments_shipped")}, results=res), a.out)
    else:
        with open(a.picks, encoding="utf-8") as f:
            picks = json.load(f)
        emit(c.evidence(picks, split(a.terms), a.comment_limit), a.out)


if __name__ == "__main__":
    main()
