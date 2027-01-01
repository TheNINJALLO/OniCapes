# Oni wardrobe integration for Bedrock 2259

Oni Capes 0.11.1 uses Endstone 0.11.19's packet hooks and a private in-world scene. The client draws ordinary maps, a player actor and the camera view. Search opens Bedrock's built-in sign editor. There are no wardrobe UI resource overrides, DDUI or server forms. The [separate investigation](ui-abi.md) covers the built-in Persona screen and its limitations.

## Open from a server interaction

An existing Endstone integration can call the following methods on the server thread. Here `oni` is the running Oni Capes plugin instance. Choose one call per interaction. Each open replaces any previous session for that player.

| Player destination | Call |
| --- | --- |
| [Main menu](wardrobe-menu.jpg) | `oni.wardrobe.open(player)` |
| [Full gallery](wardrobe.jpg) | `oni.wardrobe.open(player, landing="gallery")` |
| [Collections](wardrobe-collections.jpg) | `oni.wardrobe.open(player, landing="groups")` |
| Progression | `oni.wardrobe.open(player, landing="progress")` |
| Private slots | `oni.wardrobe.open(player, landing="designs")` |
| [Search editor](wardrobe-search.jpg) | `oni.wardrobe.open(player, landing="search")` |
| [Pre-filtered gallery](wardrobe-results.jpg) | `oni.wardrobe.open(player, query="winter")` |

The [menu](../src/endstone_oni_capes/studio_menu.py) uses the player's available designs for regular browsing. The built-in presenter keeps locked reward previews separate from the wearable snapshot. A locked ID never enters the selection token. [Event hooks](PROGRESSION.md#event-settings) let other plugins report server-verified results. Empty groups are omitted. Back from a collection preserves the previous row and page. Back from an in-menu search highlights Search again. Browse capes restores the full selection while retaining the preview if possible. A caller-supplied query restricts the original token, so Back requests a fresh catalogue and token.

## Device and controls

The platform badge comes from Endstone's `Player.device_os`. The mappings follow `EndstonePlayer` in `src/endstone/core/player.cpp` and `BuildPlatform` in `src/bedrock/platform/build_platform.h` in the 0.11.19 SDK.

| Badge | Examples of reported systems | Initial prompts |
| --- | --- | --- |
| PC | Windows, macOS, Linux | Keyboard and mouse |
| Mobile | Android, iOS, Amazon | Touch |
| Console | Xbox, PlayStation, Switch | Controller |
| Unknown | Missing or unrecognized system | Slot, jump and sneak |

While a room is open, [PlayerAuthInput](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/player-auth-input-packet/) supplies the active input mode. Mouse (1) selects keyboard hints, touch (2) selects tap controls, and gamepad (3) or combined gamepad and mouse (5) selects controller hints. The plugin also treats legacy mode 4 as a controller. These hints can change during a session. They never determine cape access. The reported OS cannot prove which physical device a player owns. `oni.studio.controls(player)` returns the platform and last observed control profile, using the platform default until input is available.

The [control guide](../README.md#controls) lists the bindings. On touch the wardrobe keeps the normal hotbar visible unless another plugin has hidden it. It returns to slot 5 after a tap so the same slot can be pressed repeatedly. No inventory item is created or replaced. The camera and menu artwork are private to each connection.

## Search lifecycle

1. Search finds a nearby air cell and sends a private standing sign and block actor to the viewer. A real sign is never edited. If there is no room, the menu remains available.
2. On the next update, [OpenSign](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/open-sign-packet/) opens the front side of the sign. Normal wardrobe navigation pauses during editing.
3. The receive hook consumes block actor replies only for the viewer and position of the open editor. Only the first reply is used. The game thread checks the NBT root, sign ID, coordinates, front text, size and field bounds. No search string is executed, broadcast in chat or written to the player's preferences.
4. The plugin restores the current block display and removes the temporary sign from the room. Blank input cancels. A valid query of up to 80 characters filters the accessible snapshot by name, ID, category, section, description or creator. Invalid input and empty results return to Search. The editor expires after 75 seconds. Closing the room also removes its previews.

## Integration points

- [OniCapes](../src/endstone_oni_capes/plugin.py) registers the presenter only when the active server and selected codec both match 2259. The catalogue and wardrobe code run on the server thread. The plugin ticks the presenter every two ticks.
- [WardrobeAPI](../src/endstone_oni_capes/wardrobe.py) exposes `catalogue(player, query="")`, `open(player, query="", *, landing="home")`, `select(player, token, cape_id)`, `close(player, token)` and `invalidate(player)`. The immutable snapshot includes the saved selection, IDs, display names, categories, descriptions, creators, dimensions, RGBA bytes and digests.
- [Studio](../src/endstone_oni_capes/studio.py) owns the default `bind(present, dismiss)` registration. Its `present(player, token, catalogue)` creates one room for that player. `dismiss(who, token)` releases its effects on close, replacement, selection, unbind or shutdown. A different presenter must first release the built-in binding with `oni.studio.unbind()`. Binding is exclusive.
- A session token stays inside the server. Any selection must come from the authenticated viewer. A new session invalidates the previous token. Interaction renews the 120-second idle deadline. Confirmation consumes the token and rechecks permission, current access, the enabled flag and the previewed artwork digest. The existing selection routine applies the cooldown and writes the preference.
- [Studio art](../src/endstone_oni_capes/studio_art.py) renders a 512 by 384 RGBA canvas using a small pixel font and the 10 by 16 outer face of each cape. A tile is 128 by 128. Each connection reuses twelve map IDs. The initial pixels total 768 KiB before compression. Later changes use a bounding rectangle per changed tile. An idle view sends no repeated map frames.

## Packet boundary

The [wire helpers](../src/endstone_oni_capes/studio_wire.py) receive or build the bytes after the Bedrock game packet header. `Player.send_packet(packet_id, payload)` supplies the ID separately, through Endstone's C++ `EndstonePlayer::sendPacket(int, std::string_view)` boundary. Endstone handles the session, compression and transport. These layouts are version-specific. See the [2259 reference](https://mojang.github.io/bedrock-protocol-docs/1.26.71/) and [camera documentation](https://learn.microsoft.com/en-us/minecraft/creator/documents/camerasystem/cameracommandintroduction?view=minecraft-bedrock-stable).

| Direction and ID | Role |
| --- | --- |
| Observe server 198 | Read the preset catalogue during login and look up `minecraft:free` by name. A missing or undecodable preset disables opening. |
| Send 196, [308](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/set-hud-packet/) | Temporarily lock movement and hide the relevant HUD elements. Preserve touch controls (3) and manage the hotbar (5) according to the active controls and previous HUD state. |
| Send 21, 56 | Show a backing wall and twelve glow frames to the requesting connection. Frame block actors reference synthetic filled map IDs. Runtime IDs come from the running block registry. |
| Send 67 | Send a creation list with the map's own ID and the initial RGBA pixels. Subsequent texture rectangles omit the creation list. |
| Send 63, 12 | Bind a random preview UUID to the viewer's captured appearance with the chosen cape and spawn a private player model at its feet position. |
| Send [300](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/camera-instruction-packet/) | Position the free camera in front of the wall. Apply a temporary field of view of 65 degrees. |
| Observe held item changes | Use `PlayerItemHeldEvent` for menu focus, page wrapping and touch actions. Ignore slot changes made by the presenter itself. |
| Observe 44, [144](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/player-auth-input-packet/) | Swing action 1 opens a row or turns the model in a gallery. Jump press 60 opens or equips. Sneak press 63 goes back or exits. Read the input mode after the flags. The movement packet passes through unchanged. |
| Send 21, 56, [303](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/open-sign-packet/) | Show the temporary sign. The editor payload contains the block position followed by a true front-side flag. |
| Receive 56 | Consume the pending sign reply at the matching position. Store at most 8 KiB until the next update. Other positions and viewers pass through. |
| Send 19, [93](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/player-skin-packet/) | Rotate the preview using the MovePlayer eye offset of 1.62. Skin changes target the preview UUID. Mark synthetic appearance packets as own sends to keep them out of the player's original appearance cache. |
| Send 300, 196, 308, 14, 63, 21 | Clear owned camera effects, restore controls and HUD, remove the model and its list identity, and resend real block states in the same dimension. Restore the original hotbar slot. |

The real player stays in the world. Only empty space is used. No level block, map item, teleport or permanent actor is created. The plugin guards interactions by viewers and closes on incoming damage, movement away from the original position, death, dimension change, teleport, another container or form, or loss of eligibility. A replacement camera or input lock from another plugin takes precedence. Other plugins' form payloads remain untouched.

## Verification

- For v0.11.1, a fresh install and an upgrade using data generated with the v0.11.0 wheel both ran on Windows BDS 1.26.71.1 and Endstone 0.11.19. The server selected codec 2259, enabled the private 3D wardrobe, loaded 300 capes and served Creator Studio. The saved selection, grants, progression settings, progress and catalogue were unchanged after shutdown. These checks ran without a connected client.
- Offline inspection of the Linux BDS archive and 0.11.19 SDK matched the server and SDK fields in [the build report](build-check.json).

### Earlier client tests

- Windows BDS 1.26.71.1, Endstone 0.11.18, protocol 2259 and an authenticated Windows Bedrock client on a loopback-only test server. The packaged wheel loaded 300 designs. The original Linux archive was inspected offline.
- The final 0.10.0 run used just `/capes`. The menu showed PC and keyboard. Closing a blank sign returned to Search. Entering `winter` produced 24 matches over three pages. Collections showed five groups. Holidays opened a three-page list. Yule / Winter Solstice showed 10 designs over two pages. Back restored the previous highlight. Browse returned to 34 pages. Exit after [rotating Garden Wings](wardrobe-turn.jpg) restored first-person view and hotbar slot 1. The wardrobe count was zero after exit and the appearance cache was empty after logout.
- Earlier 0.9.0 checks covered equipping Glacial Peaks, the [third-person result](wardrobe-equipped.jpg), idle exit and reconnect. The saved staging cape was restored to Kingdom Crest. That earlier test displayed a slow-server warning. Later single-player samples reported 20 TPS. The cause of the warning was not established.
- Players have confirmed the wardrobe works on PlayStation and Xbox. Physical testing on Switch, Android and iOS is still pending.
- The [offline tests](../tests/test_studio.py) cover device mappings, changing input modes, touch taps, controller navigation, menu state, malformed and unrelated sign replies, two viewers, tile reconstruction, access changes, external camera and HUD state, send failures and cleanup. Other aspect ratios, other add-ons, concurrent load and other dimensions still need deployment-specific validation.
