# Oni Capes

Oni Capes is an Endstone plugin for Minecraft Bedrock. Players can try on 300 original cape designs in a private 3D wardrobe, turn their character to check the fit and save a favorite on the server.

**Version 0.10.0** runs on Endstone 0.11.18 with Bedrock Dedicated Server 1.26.71.1 (protocol 2259).

[Download the plugin](https://github.com/TheNINJALLO/OniCapes/releases/download/v0.10.0/endstone_oni_capes-0.10.0-py3-none-any.whl) · [Installation](#install) · [Release notes and checksums](https://github.com/TheNINJALLO/OniCapes/releases/tag/v0.10.0)

## Player guide

[Video walkthrough (MP4, 1 min 56 sec)](https://github.com/TheNINJALLO/OniCapes/releases/download/v0.10.0/Oni-Capes-How-To.mp4) · [English captions (SRT)](https://github.com/TheNINJALLO/OniCapes/releases/download/v0.10.0/Oni-Capes-How-To.srt)

The walkthrough shows the Windows client in game. Skip to 0:55 for sign search, 1:14 for equipping a cape, 1:32 for the controller guide or 1:42 for touch controls.

Run `/capes` or `/cape` on dry ground. **Browse capes**, **Search**, **Collections** and **Exit** share the same private 3D wardrobe. A player can search, clear a filter, change collections and equip without entering another command.

![Oni Capes wardrobe menu in Minecraft for Windows](docs/wardrobe-menu.jpg)

## Find a cape

1. Highlight **Search** and open it. On PC press **2**, then **Space**.
2. Type a name or theme such as `winter` on the blank sign. Use the normal game text keyboard. Close the editor to search, using **Esc** on Windows. Leave the sign blank to cancel.
3. The gallery shows only eligible matches. Browse to preview on your own model. Use Equip to save or Back to return to the menu. **Browse capes** clears the filter. **Collections** also lets you explore by theme and subcategory without typing.

Search uses Bedrock's sign editor on an empty space visible only to that player. No text goes into chat or a server command. The plugin reads the front of that temporary sign, then restores the real block display. The search matches names, IDs, descriptions, categories, creators and collection groups. A sign is limited by the game's line widths. If no matches are found, Search stays highlighted so you can try again.

[Sign search](docs/wardrobe-search.jpg) · [Search results](docs/wardrobe-results.jpg) · [Gallery](docs/wardrobe.jpg) · [Turned preview](docs/wardrobe-turn.jpg) · [Cape equipped in third person](docs/wardrobe-equipped.jpg)

## Controls

The badge shows the reported platform and current input. A PC with a gamepad uses controller hints. Switching back to a mouse or to touch updates the controls while the wardrobe is open.

| Action | Keyboard and mouse | Controller | Touch |
| --- | --- | --- | --- |
| Move or browse | Wheel or numbered hotbar keys | Cycle hotbar left or right | Tap hotbar slot 1 or 2 |
| Open highlighted row | Space or left click | Jump or attack | Tap slot 3 |
| Turn preview | Left click | Attack | Tap slot 6 or use attack |
| Equip preview and leave | Space | Jump | Tap slot 3 |
| Back, or exit from home | Shift | Sneak | Tap slot 4 |

The numbers refer to hotbar positions. On touch, slot 5 is the neutral position between taps. The display is a map wall, so aim and pointer position do not select a row. Scroll across the ends of the page to continue. A gold check marks the saved cape. Back cancels a preview without saving. Minecraft's Escape key outside the text editor opens the pause menu. Resume and use Back or `/capes close` to leave.

The server keeps simulating the player. Damage or teleporting interrupts the preview. The hotbar selection temporarily follows the controls and is restored on exit. The plugin never replaces inventory items. A session ends after two minutes without activity.

Existing command shortcuts remain available, including `/capes wardrobe status`, `/capes list`, `/capes set <id>`, `/capes none` and `/capes original`. Access checks, staff grants and denies still apply.

## Install

1. Use Endstone 0.11.18 with BDS 1.26.71.1, protocol 2259. Stop the server and back up the world and `plugins/oni_capes`.
2. Move any older Oni Capes wheel out of `plugins`. Copy [endstone_oni_capes-0.10.0-py3-none-any.whl](https://github.com/TheNINJALLO/OniCapes/releases/download/v0.10.0/endstone_oni_capes-0.10.0-py3-none-any.whl) into `plugins`. Keep the existing data directory.
3. Restart and reconnect. The camera presets arrive during login. If the camera is busy, finish the other sequence and try again.
4. Open `/capes` as a player with access. The 300 bundled designs fill 34 gallery pages when all are allowed. If no capes are permitted, the plugin explains this in chat.

The wardrobe uses no JSON UI override, DDUI panel, ActionForm or ModalForm. It leaves the public Dressing Room and store alone. Separate staff, creator and compatibility tools keep their original forms. The optional artwork publisher creates a texture-only pack. The wardrobe reads cape pixels directly.

**Upgrading from the retired 0.8.0 UI test only.** Set `enabled` to true in `plugins/oni_capes/cape-images.json` during migration. Run `capesadmin pack sync` and `capesadmin pack status`. Verify `published` and `contains_ui_overrides` false. Resolve any pack ownership errors. Previous owned files are backed up under `plugins/oni_capes/cape-image-backups`. Restart and reconnect, then verify `legacy_ui_at_startup` is false. You can disable publishing again after migration.

## Scope and development

Live device testing used Minecraft for Windows 26.71 and one player. The Linux server archive was inspected statically. Touch, controller, console, simultaneous players, other camera plugins and unusual aspect ratios need physical device or deployment testing. The stage requires nearby clear air. Character Creator and Marketplace outfits still depend on the client resolving those assets.

[Packet hooks and ABI](docs/studio.md) · [Native Dressing Room investigation](docs/ui-abi.md)

```sh
python -m pip install -e ".[test]" build
python -m pytest -q
python -m build --wheel
```
