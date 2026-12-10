---
name: patch-precedent
description: Before a game developer ships a change, find comparable changes other Steam games already shipped and show what happened next (thumbs on the announcement, reviews and players before and after, what players said and why, whether the studio walked it back), then sum up the minefields, what players accepted, and a checklist. Use when someone describes a change they plan to make to a game (a nerf, a price change, an account requirement, removing a mode) and asks how changes like it landed.
---

# Patch Precedent

The person describes a change they plan to ship. You find comparable changes other games already
shipped, show what happened next, and sum up what to avoid and what to check. A small Python script
(standard library only) does the searching and counting over a public corpus of Steam announcements;
you do the reading and judging.

**The script** is `scripts/precedent.py` in this skill's folder. Run it with `python3` (on Windows
`py -3`). On first use it downloads the corpus (about 40 MB) from
`https://wdeng123.github.io/patch-precedent/data/` into `~/.cache/patch-precedent/`; later runs use the
cache. If the network blocks that host, tell the person: they can allow it, or download the files
themselves and set `PATCH_PRECEDENT_DATA` to a folder URL that serves them. Write working files
(`search.json`, `picks.json`, `evidence.json`) to a scratch folder, never into this skill's folder.

Run `python3 scripts/precedent.py info` once to see which games the corpus holds and when it was built.

## 1. Search

Restate the change as one English sentence, the way patch notes would phrase it, even if the person
wrote in another language. Add the words patch notes use ("reduced damage", "nerf", "account linking",
"no longer required"). Then:

```
python3 scripts/precedent.py search --text "<the change in English>" \
  --terms "<word>,<word>,<phrase>" --kinds "<kind>" --directions "<direction>" \
  --tags "<Steam tags of their game, most important first>" --out search.json
```

- `kinds`: balance, difficulty, economy, monetization, progression, online, ui_ux, technical, modding,
  social, content, presentation, narrative.
- `directions`: restrict (nerf, limit, require), loosen (buff, relax), add, remove, rework, revert.
- `tags` use Steam's tag words ("Online Co-Op", "Souls-like", "Roguelike", "City Builder"). With tags,
  each result is grouped as `similar_games` or `other_games`; without them, everything is one group.
- If the shortlist is thin or off target, change the terms and search again; two or three rounds is
  normal. Search one sub-change at a time when the plan bundles several.

## 2. Keep only true precedents

Read the matched lines of every result. Keep one only if a developer would say "they did basically
this": the same mechanism and the same direction. A buff is not a precedent for a nerf; a cosmetic
store item is not a precedent for a battle-pass price change; boilerplate (legal text, Twitch drops) is
never a precedent. Keep 3 to 8, at most 2 per game, games like theirs first. For each, write one plain
sentence on why it is comparable and note the change ids you rely on. If nothing is comparable, say so
plainly and stop: do not pad.

## 3. Gather the record

Write `picks.json` as `[{"gid": "<gid>", "change_ids": [<id>, ...]}, ...]`, then:

```
python3 scripts/precedent.py evidence --picks picks.json --terms "<the key words>" --out evidence.json
```

For each precedent this returns the announcement link and its thumbs compared with that game's usual
share of thumbs-down, Steam's positive review share the month before and the month after, concurrent
players two weeks before and after, the earliest comments that mention the change (each with a link to
the original post), other announcements from two weeks before to a month after, and later changes in
the same game that may have walked it back.

## 4. Read what players said

For each precedent, read its comments and code every on-topic one:

- stance: support, oppose, split (accepts one part of the update and rejects another), or none.
- reasons, as short labels you reuse across precedents: fairness, challenge, tedium or fun, performance,
  accessibility, "I missed the old version", legitimacy, money or value, trust (broken promise, changed
  after purchase), platform or account, privacy, workaround (rollback, mods), "make it optional".
- Skip bait, jokes and off-topic comments.

Report counts with their denominator and 2 to 4 short quotes with their links. Say that these are draft
codes by Claude, from the earliest commenters under one announcement, who mostly react to reading the
notes rather than to playing.

## 5. Walk-backs and confounders

Read `possible_walkbacks`: most are unrelated. Say yes (reversed), partly (softened or made optional) or
no, and quote and link the later change when there is one. Look at `same_window_events`: a sale, a DLC
or another big patch in the window mixes the review and player numbers, so say so.

## 6. Answer

Give each precedent a verdict: backlash, accepted, mixed or unclear. Then write, in the person's
language:

- one sentence on how changes like this landed, with the count behind it;
- where it went wrong, each point tied to a precedent;
- what players accepted, tied to precedents;
- 3 to 6 things to do or decide before shipping;
- a short value read: the players' side and the studio's side, in proxies (sentiment, review volume,
  concurrent players). There is no revenue data; say so.

Plain language, every claim traceable to a precedent and its link. Offer to put the result on a page if
they want to share it. The same search runs in a browser at https://wdeng123.github.io/patch-precedent/
for anyone who wants to look without Claude.

## Limits to state when they matter

- The corpus is a set of Steam games (see `info`); a change no game in it has made will find nothing.
- Steam does not give single reviews by date, so the review numbers are monthly.
- Some games' comment threads sit behind Steam's mature-content check and are not included.
- Comments come only from Steam announcement threads, not Reddit or YouTube.
