# Progression and private designs

[Player guide](../README.md#player-guide) · [Commands](../COMMANDS.md#progression) · [Web app](WEB_APP.md#create-and-submit-a-cape)

Open **Progression** from the wardrobe. Choose a track to inspect its goals, preview its capes and turn your character. On a locked cape, **Goals** returns to the challenge. Search, the regular gallery and random selection use only wearable designs. **New rewards** shows completed collections until you open each reward. All progress panels stay inside the wardrobe.

| Collection | Designs | How to earn them |
| --- | ---: | --- |
| The Kingdom | 5 | Available from the first visit |
| Seasons | 40 | Three goals per season, ten capes each |
| Communities | 15 | Three goals per community, five capes each |
| Holidays | 200 | Three goals per festival, ten capes each |
| Originals | 40 | Ten at each of 25, 50, 100 and 250 active hours |

<p align="center">
  <img src="assets/reward-goals.png" width="48%" alt="Winter goals and progress bars">
  <img src="assets/reward-locked.png" width="48%" alt="Winter previews with lock icons">
</p>

These are rendered wardrobe maps. The game draws your character separately over the stand.

<p align="center">
  <img src="assets/reward-unlocked.png" width="48%" alt="Choose an earned community cape">
  <img src="assets/reward-milestone.png" width="48%" alt="Active hours needed for design slots">
</p>

## Design slots

| Active hours | Total slots | Original capes earned so far |
| ---: | ---: | ---: |
| First join | 1 | 0 |
| 25 | 2 | 10 |
| 50 | 2 | 20 |
| 100 | 3 | 30 |
| 250 | 5 | 40 |

One build contest award adds one permanent slot. Repeating the award has no further effect. Under **My designs**, choose **Link slot**, open the [phone builder](WEB_APP.md#create-and-submit-a-cape) and link your player. After approval, reopen **My designs → Wear designs**. The approved version stays in the wardrobe while staff review a replacement. Approval updates the same ID, including a saved selection. Only that player can wear it.

One submission per slot may be pending, up to three per player at once. Players can edit freely and submit a replacement 30 days after that slot's last approval. Requested revisions are available with a fresh code and do not restart the wait. Save PNGs locally before closing the page. Staff can purge review history, including rejected drafts and their notes. Approved private designs survive that purge.

## Install and upgrade

Back up the complete `plugins/oni_capes/` directory with the server stopped. Replace the old wheel and keep one version in `plugins/`. Version 0.11.1 keeps the v0.11.0 progression files. A fresh install creates `progression.json` and `progress.json`. Allow the server to finish starting before editing either file.

- New and returning players start with the Kingdom set. Existing direct grants, extra groups, explicit blocks and disabled designs keep their effect. A previously saved bundled cape is retained for that player, even if its event has not run yet. Previously available unsaved designs now follow progression. Old approvals and pending uploads keep their original review workflow.
- `base_capes` membership makes a linked design eligible for progression. Removing a player from that group removes this access route, while other grants remain. Staff can make an exception for a single ID with `capesadmin grant`. Existing operators retain access to all eligible bundled IDs. Test player progression with a regular account.
- Set `enabled` to `false` in `progression.json` and run `capesadmin reload` to restore all eligible bundled capes and open all five standard design slots. Progress tracking pauses and existing scores stay saved. The review requirement still applies.
- Back up `management.json`, `progress.json`, `players.json`, `catalogue.json`, `capes/` and `submissions/` together. For a downgrade restore your full pre-upgrade backup. Older releases cannot read the added private design records.

## Event settings

Open `plugins/oni_capes/progression.json`. Save changes, then run `capesadmin reload`. Leave `progress.json` to the server. It checkpoints scores about once per minute and at clean shutdown. A crash may lose the last interval. Previously earned collections stay unlocked when events close.

```json
{
  "version": 1,
  "enabled": true,
  "idle_seconds": 120,
  "seasons": ["calendar"],
  "holidays": ["calendar"],
  "communities": ["exiled", "dominion", "midgard"],
  "objectives": {}
}
```

Movement, breaking blocks and placing blocks start or refresh activity. The default inactivity cutoff is two minutes, adjustable from 10 to 600 seconds. Time spent offline, in the wardrobe or with the appearance engine paused earns no credit. The server samples distance about once per second. Large jumps and dimension changes do not count as travel.

- **Seasons** follow UTC months with winter in December–February, spring in March–May, summer in June–August and autumn in September–November. Replace `["calendar"]` with `["winter"]` to host Winter at any time.
- **Holidays** use fixed UTC windows for New Year, Valentine's Day, St Patrick's Day, Earth Day, Cinco de Mayo, Independence Day, Halloween, Day of the Dead, Christmas and Yule. [See the date table](../src/endstone_oni_capes/progression.py). Open movable festivals explicitly, for example `["calendar", "easter"]`, then remove the ID after your event. An empty list pauses the category.
- **Communities** run whenever their IDs appear in the list. The default challenges count gameplay actions. For organized competitions, use your own event signals or staff awards.

Use `capesadmin progress list` for every track ID and the current rotation. Automatic goals count regular server events. In Winter, place one campfire, chop 16 spruce logs and walk 100 blocks on ice. These goals work without a custom map. For a mapped event, replace `objectives` with an entry like this one.

```json
{
  "winter": [
    ["Light the summit beacon", "event:summit", 1],
    ["Chop spruce logs", "break:spruce_log", 16],
    ["Finish the ice trail", "event:ice_trail", 1]
  ]
}
```

Each active event has exactly three goals. Each goal has a display label, a signal and a target from 1 to 99,999. Use `break:<block>` or `place:<block>` with a Bedrock block ID without the `minecraft:` prefix. Use `walk` for grounded horizontal distance and `ice` for grounded distance on ice. Goals share counters by track and position. Avoid reordering objectives mid-event.

For an `event:` signal, call `oni.record_event(player, "summit")` on the server thread after your minigame verifies the action. This increments matching active goals. For a one-time result use `oni.award_goal(player, "winter", 1)` or the [staff command](../COMMANDS.md#progression). A direct award can complete a goal outside its normal window. Player input cannot declare completion.
