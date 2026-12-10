# Patch Precedent (Claude plugin)

Before you ship a change to a game, see how comparable changes landed in other games. Describe the
change you plan (a nerf, a price change, an account requirement, removing a mode) and Claude finds
changes other Steam games already shipped, then shows what happened next: thumbs on the announcement,
reviews and concurrent players before and after, what players said and why (linked to the original
posts), and whether the studio walked it back. It ends with what to avoid, what players accepted, and a
checklist.

## Install

**Claude Code**

    /plugin marketplace add wdeng123/patch-precedent-marketplace
    /plugin install patch-precedent@wdeng123-plugins

Then quit Claude Code and start it again.

**Cowork**: Customize, Plugins, Add marketplace, paste `wdeng123/patch-precedent-marketplace`, then
install **patch-precedent**.

Then ask, for example: *"We plan to require players to link a PlayStation Network account to keep
playing. How did changes like that land in other games?"*

## What you need

- Python 3 (standard library only; nothing to install). On Windows the skill runs `py -3`.
- Internet access to `wdeng123.github.io`: on first use the skill downloads the corpus (about 40 MB)
  into `~/.cache/patch-precedent/`. No account, key or token.
- If your network blocks that host, serve the files in `data/` of
  https://github.com/wdeng123/patch-precedent yourself and set `PATCH_PRECEDENT_DATA` to that folder's URL.

No Claude? The same search runs in a browser: https://wdeng123.github.io/patch-precedent/

## What it cannot do

- It knows only the games in its corpus (18 Steam games in the first release); a change none of them
  made returns nothing comparable.
- Review numbers are monthly (Steam gives no single reviews by date), so other events in the same month
  are mixed in. There is no revenue data; "value" means sentiment and activity.
- Comments come from Steam announcement threads only, not Reddit or YouTube, and they mostly react to
  reading the notes, not to playing. Games behind Steam's mature-content check have no comments.
- Stance and reason codes are Claude's drafts; check them against the linked posts before citing them.

## License

MIT, see [LICENSE](LICENSE). The corpus is collected from public Steam pages, steamspy.com and
steamcharts.com; the code is the author's own.
