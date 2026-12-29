# Oni Capes commands

[README](README.md) · [Player commands](#player-commands) · [Access and groups](#access-and-groups) · [Submissions](#submissions) · [Administration](#administration) · [Web app guide](docs/WEB_APP.md)

Use the leading `/` in Minecraft. Omit it in the server console. Replace `<required>` and `[optional]` arguments with your values and leave out the brackets. Quote names with spaces.

| Command | Who can use it |
| --- | --- |
| `/capes` or `/cape` | Players with `oni_capes.use`. Everyone has it by default. |
| `/capesadmin` | The server console and players with `oni_capes.admin`. Operators have it by default. |

Players start with the wardrobe, five Kingdom capes and one private design slot. The website has [separate staff accounts](docs/WEB_APP.md#staff-accounts). Custom designs have their own access rules.

## Player commands

Start with **`/capes`**. Use the [wardrobe controls](README.md#controls) to browse, search, turn and equip without typing another command. Every player command below also accepts the shorter `/cape` prefix.

| Command | What it does |
| --- | --- |
| `/capes`, `/capes menu`, `/capes wardrobe` | Open the main wardrobe. |
| `/capes catalog`, `/capes catalogue` | Go straight to the gallery. |
| `/capes category` | Browse collections by theme. |
| `/capes search` | Open the private sign editor. Close a blank sign to cancel. |
| `/capes search <words>` | Jump to matching designs, such as `/capes search kingdom`. |
| `/capes list` | Print the IDs you can wear. |
| `/capes set <id>`, `/capes <id>` | Save and equip a cape, for example `/capes set tk_royal_standard`. |
| `/capes random` | Choose a random cape you can wear. |
| `/capes none`, `/capes hide` | Hide your cape on this server, including your own cape. |
| `/capes original`, `/capes reset`, `/capes off` | Clear the server selection and restore your original appearance. |
| `/capes refresh` | Reapply your saved selection. The selection cooldown still applies. |
| `/capes progress` | Open Progression to check goals and rewards. |
| `/capes designs`, `/capes submit` | Open **My designs** and select a slot for a [one-use creator code](docs/WEB_APP.md#create-and-submit-a-cape). |
| `/capes inbox` | Read up to 20 recent review messages, including those already delivered. |
| `/capes status` | Check your selection, appearance and compatibility mode. |
| `/capes wardrobe status`, `/capes wardrobe check` | Also check the wardrobe registration, camera, platform and active controls. |

### While the wardrobe is open

| Command | What it does |
| --- | --- |
| `/capes prev`, `/capes next` | Move one row or one cape. |
| `/capes page <number>` | Jump to a gallery page, starting at `1`. Each page holds up to nine capes. |
| `/capes turn` | Rotate the gallery preview. |
| `/capes equip` | Save the previewed cape and exit the gallery. |
| `/capes close` | Close the wardrobe without saving the preview. |

### Skin compatibility

`/capes compat` opens the compatibility settings. Use `/capes compat <mode>` to save one of the modes below. `/capes compatibility` works the same way.

| Mode | Behavior |
| --- | --- |
| `auto` | Default. Repairs missing cape attachments with the standard server settings. |
| `cape_only` | Removes an existing cape accessory when applying the server cape. |
| `refresh` | Tries a different skin cache ID. This mode is experimental. |
| `preserve` | Keeps the original cape accessory and skips attachment repair. |

Return to the default with `/capes compat auto`. Use `/capes original` to restore the original appearance.

## Access and groups

The base group provides access to the five Kingdom capes and earned rewards. Operators retain bundled access. After a player joins, replace `River` with their name and check their access in the server console.

```text
capesadmin base status River
```

Use a previously seen name, `xuid:<digits>` or `uuid:<UUID>` for access changes. For an ambiguous name, use the verified identity stored by the server. The separate `set` and `refresh` commands require an exact online name when targeting a player.

| Command | Effect |
| --- | --- |
| `/capesadmin base`, `/capesadmin base status [player]` | Show linked cape and member counts. Include a player to check membership, direct grants and blocks. |
| `/capesadmin base grant <player>` | Restore default base access after a revocation. Custom designs stay separate. |
| `/capesadmin base revoke <player>` | Remove default base access for this player across reconnects and restarts. Other grants remain. |
| `/capesadmin grant <id> <player>` | Grant one cape directly. |
| `/capesadmin revoke <id> <player>` | Remove only the direct grant. |
| `/capesadmin deny <id> <player>` | Block one cape for this player across all access routes. |
| `/capesadmin undeny <id> <player>` | Remove the block and let the existing rules apply. |
| `/capesadmin access <id> public` | Make the cape public and **clear its groups and permission node**. |
| `/capesadmin access <id> restricted` | Require an unlock such as a grant, group or permission. Previously cleared groups stay cleared. |
| `/capesadmin enable <id>`, `/capesadmin disable <id>` | Allow normal access checks or disable the cape for everyone. |
| `/capesadmin show <id>`, `/capesadmin hide <id>` | Show or hide the design in the public catalogue. Players who have access can still wear a hidden cape. |
| `/capesadmin group create <group> [display name]` | Create an access group. |
| `/capesadmin group add <group> <player>` | Add a member. |
| `/capesadmin group remove <group> <player>` | Remove a member. |
| `/capesadmin groups <id> <group1,group2>` | Set the cape to restricted and replace its group list. Use one ID or a comma-separated list without spaces. |
| `/capesadmin groups <id> none` | Clear the group list and keep the cape restricted. |

**Why can a player still wear a revoked cape?** A direct grant, group membership, permission or public access can each allow the same cape. Operators also have access to the bundled designs. A disabled cape or an explicit block takes priority over every route, including operator access.

### Example for an event

After approving a custom design as `moonrise`, give a group access to it. This replaces the cape's existing group list. Direct grants to its creator remain in place.

```text
/capesadmin group create winter_winners "Winter winners"
/capesadmin group add winter_winners "River Stone"
/capesadmin groups moonrise winter_winners
```

## Progression

Players can use the wardrobe menu for all progression and creator actions after opening `/capes`. The controls below are for staff and server integrations. A goal or contest award counts once. Awards persist across restarts and can be made outside the event calendar.

| Staff command | Effect |
| --- | --- |
| `/capesadmin progress list` | Show all event IDs and the active rotation. |
| `/capesadmin progress status <player>` | Inspect active seconds, design slots, goals and earned collections. |
| `/capesadmin progress goal <track> <1-3> <player>` | Complete one verified objective. |
| `/capesadmin progress complete <track> <player>` | Complete all three goals for an event. |
| `/capesadmin progress contest <player>` | Award the single bonus design slot. |

For example, `capesadmin progress goal winter 3 River` completes River's third Winter goal. These actions are also available under **Player access** in the staff panel. [Set up events](docs/PROGRESSION.md#event-settings).

## Submissions

A submission ID identifies an upload awaiting review. A cape ID identifies the published design. Use a new cape or group ID of 1–48 lowercase letters, digits or underscores, beginning with a letter or digit. Avoid command names.

For file imports, put the 64 × 32 PNG in `plugins/oni_capes/incoming/` before running the command.

| Command | Effect |
| --- | --- |
| `/capesadmin import <filename.png> [display name]` | Queue a PNG for review. Pass just the filename, without a path. |
| `/capesadmin queue` | Open the review menu in game or print pending IDs and names in the console. |
| `/capesadmin approve <submission>` | Approve a verified private slot. The server keeps it private and assigns its stable ID. |
| `/capesadmin approve <submission> <id> [access] [author option]` | Publish under a new cape ID with the access choices below. |
| `/capesadmin reject <submission> <reason>` | Decline a design and send the reason to its verified submitter. |
| `/capesadmin recover <submission>` | Return an approved but unpublished entry to pending review after an interrupted write. Inspect it again before approving. |
| `/capesadmin audit` | Print the five most recent management records. |

For shared catalogue imports and pre-upgrade submissions, approval defaults to `restricted` and grants the specific cape to the verified submitter if present. Use `public` to allow everyone subject to blocks. Specify access before the optional `author` or `noauthor` argument. A file import has no verified submitter, so use `noauthor` and grant the cape manually if needed.

```text
/capesadmin import moonrise.png "Moonrise"
/capesadmin queue
```

Replace `<submission>` with the ID from that queue. This example keeps the imported design restricted and gives it to River.

```text
/capesadmin approve <submission> moonrise restricted noauthor
/capesadmin grant moonrise River
```

The [web review guide](docs/WEB_APP.md#review-a-submission) covers the same workflow with texture previews. Approval leaves the player's current selection unchanged.

## Administration

| Command | Effect |
| --- | --- |
| `/capesadmin` | Open the staff panel in game or print server status in the console. |
| `/capesadmin panel` | Open the staff panel in game or list cape IDs in the console. |
| `/capesadmin catalog`, `/capesadmin catalogue` | Open the admin catalogue in game or list all IDs in the console. |
| `/capesadmin help`, `/capesadmin staff` | Show the management command summary. Manage staff accounts in the browser. |
| `/capesadmin set <id> <player>` | Save a selection for an online player. Also accepts `none` or `original`. Bypasses the cooldown and checks cape access. |
| `/capesadmin refresh [player]` | Queue an appearance update for one online player or all active cached players. |
| `/capesadmin status` | Show protocol compatibility, counts, pause state and faults. |
| `/capesadmin report` | Write `diagnostics.json` in the plugin data folder. Also available if plugin startup stops early. |
| `/capesadmin reload` | Reload plugin settings, catalogue, access, preferences and compatibility. Web service settings require a separate restart. |
| `/capesadmin off` | Pause appearance overrides for this session and queue original appearances. Saved selections remain. |
| `/capesadmin on` | Resume overrides if the protocol is supported and no fault is active. |
| `/capesadmin retry` | Clear a packet fault and resume after investigation. The protocol check still applies. |

For a persistent pause, set `enabled` to `false` in `config.json` and reload. If updates stop unexpectedly, run `status` and `report` before `retry` so you retain the diagnostic details.

### Web service and artwork

| Command | Effect |
| --- | --- |
| `/capesadmin web`, `/capesadmin web status` | Check whether the web service is running. |
| `/capesadmin web start` | Start it using the current `backend.json`. |
| `/capesadmin web stop` | Stop it for this session. Change `enabled` in `backend.json` to control autostart. |
| `/capesadmin pack`, `/capesadmin pack status` | Inspect the artwork pack and legacy cleanup status. |
| `/capesadmin pack sync` | Synchronize the texture-only pack. Restart and reconnect to receive published changes. |
| `/capesadmin pack cleanup` | Run cleanup for the retired UI pack. Review the [upgrade notes](README.md#compatibility) first. |

The 3D wardrobe reads approved cape pixels directly. Staff accounts are managed under [Staff accounts](docs/WEB_APP.md#staff-accounts) in the browser.

[Back to Oni Capes](README.md) · [Web app guide](docs/WEB_APP.md) · [Command handlers](src/endstone_oni_capes/plugin.py)
