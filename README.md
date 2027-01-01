<p align="center">
  <img src="docs/assets/banner.svg" width="100%" alt="Oni Capes — a 3D wardrobe for Minecraft Bedrock">
</p>

<p align="center">
  <a href="https://github.com/TheNINJALLO/OniCapes/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/TheNINJALLO/OniCapes?style=for-the-badge&amp;label=Release&amp;color=ffcb71"></a>
  <a href="https://github.com/TheNINJALLO/OniCapes/releases"><img alt="Release downloads" src="https://img.shields.io/github/downloads/TheNINJALLO/OniCapes/total?style=for-the-badge&amp;color=61c9b2"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/License-MIT-8ba7cf?style=for-the-badge"></a>
</p>

<p align="center">
  <img alt="Endstone 0.11.19" src="https://img.shields.io/badge/Endstone-0.11.19-52b7a8?style=flat-square">
  <img alt="BDS 1.26.71.1" src="https://img.shields.io/badge/BDS-1.26.71.1-63b8ff?style=flat-square">
  <img alt="Bedrock protocol 2259" src="https://img.shields.io/badge/Protocol-2259-9c98e3?style=flat-square">
  <img alt="300 bundled capes" src="https://img.shields.io/badge/Bundled%20capes-300-ff9074?style=flat-square">
</p>

<p align="center">
  <strong>Try on a cape, turn your character and save your favorite on the server.</strong><br>
  Oni Capes gives Bedrock players a private wardrobe and lets staff review designs made by the community.
</p>

<p align="center">
  <a href="#install">Install</a> &bull;
  <a href="#player-guide">Player guide</a> &bull;
  <a href="#controls">Controls</a> &bull;
  <a href="COMMANDS.md">Commands</a> &bull;
  <a href="docs/WEB_APP.md">Web app</a> &bull;
  <a href="docs/studio.md">Developer API</a>
</p>

<p align="center">
  <a href="docs/wardrobe-menu.jpg"><img src="docs/wardrobe-menu.jpg" width="48%" alt="The private wardrobe with Browse capes, Search, Collections and Exit"></a>
  <a href="docs/wardrobe-results.jpg"><img src="docs/wardrobe-results.jpg" width="48%" alt="Search results for winter with Winter Pine previewed on the player"></a>
</p>

<p align="center">
  <a href="https://github.com/TheNINJALLO/OniCapes/releases/download/v0.10.0/Oni-Capes-How-To.mp4"><strong>Watch the v0.10.0 walkthrough</strong> (MP4, 1m 56s)</a> &bull;
  <a href="https://github.com/TheNINJALLO/OniCapes/releases/download/v0.10.0/Oni-Capes-How-To.srt">English captions</a>
</p>

## Install

Oni Capes **v0.11.1** targets Endstone **0.11.19** with Bedrock Dedicated Server **1.26.71.1** and protocol **2259**.

[Download the plugin wheel](https://github.com/TheNINJALLO/OniCapes/releases/download/v0.11.1/endstone_oni_capes-0.11.1-py3-none-any.whl) · [Server ZIP](https://github.com/TheNINJALLO/OniCapes/releases/download/v0.11.1/OniCapes-0.11.1.zip) · [SHA-256 checksums](https://github.com/TheNINJALLO/OniCapes/releases/download/v0.11.1/SHA256SUMS.txt) · [Release notes](https://github.com/TheNINJALLO/OniCapes/releases/tag/v0.11.1)

Read the [upgrade notes](docs/PROGRESSION.md#install-and-upgrade) before replacing a previous version.

1. Stop the server. Back up your world and any existing `plugins/oni_capes/` directory.
2. Move older Oni Capes wheels out of `plugins/`. Copy the downloaded `.whl` into `plugins/` or extract the wheel from the ZIP's `plugins/` folder. Keep one copy.
3. Start the server. On a fresh install, the console should report `Oni Capes 0.11.1: 300 cape textures loaded.` Reconnect so the client receives the camera presets.
4. Join as a regular player. Open `/capes` and choose **Collections → The Kingdom**. The five starter capes should be available.

> [!IMPORTANT]
> Since v0.11.0, players start with the Kingdom set and earn other collections. Existing direct grants, blocks and previously saved bundled choices carry over. Operators retain bundled access. To keep the earlier behavior, set `enabled` to `false` in `plugins/oni_capes/progression.json` and run `capesadmin reload`.

## Progression and private designs

Choose **Progression** for seasonal expeditions, community events, holiday challenges and playtime rewards. Preview locked designs and use **Goals** to see what remains. Open **New rewards** when a track is complete. Progress stays in the wardrobe while normal gameplay stays clear.

<p align="center">
  <a href="docs/PROGRESSION.md"><img src="docs/assets/reward-goals.png" width="45%" alt="Winter objectives on the private wardrobe map"></a>
  <a href="docs/PROGRESSION.md"><img src="docs/assets/reward-locked.png" width="45%" alt="Locked Winter capes in preview mode"></a>
</p>

**My designs** starts with one private slot. Earn more at 25, 100 and 250 active hours. Link a phone or computer with the one-use code on the wardrobe wall, paint both faces, then submit for staff review. Reopen **My designs → Wear designs** after approval.

[Configure challenges and rewards](docs/PROGRESSION.md) · [Use the mobile builder](docs/WEB_APP.md#create-and-submit-a-cape) · [Award a contest slot](COMMANDS.md#progression)

## Player guide

Stand on dry ground with clear space nearby and run `/capes` or `/cape`. From here you can browse, search and equip entirely within the wardrobe.

1. Choose **Browse capes** for the gallery or **Collections** to explore by theme.
2. Select **Search** and type a name, theme or creator on the sign. Try `kingdom`. Close the editor to search, or leave it blank to cancel. Only you see the sign. Your search stays out of chat.
3. Move through the results to preview each cape. **Turn** rotates your character. **Equip** saves the selection and exits. A gold check marks your saved cape.
4. Use **Back** to leave a preview without saving. **Browse capes** clears the filter. Use **Exit** from the main menu to return to the game.

[Sign editor](docs/wardrobe-search.jpg) · [Collections](docs/wardrobe-collections.jpg) · [Gallery](docs/wardrobe.jpg) · [Turned preview](docs/wardrobe-turn.jpg) · [Equipped cape](docs/wardrobe-equipped.jpg)

**Video chapters** · 0:55 Sign search · 1:14 Equip · 1:32 Controller · 1:42 Touch

## Controls

The badge shows your platform and active input. Connect a controller on PC and the hints switch to controller actions. Select the highlighted row with the controls below. The on-screen map does not track the mouse pointer.

| Action | PC | Gamepad | Touch |
| --- | --- | --- | --- |
| Browse | Wheel or keys 1–9 | Cycle hotbar left or right | Tap slot 1 or 2 |
| Open row | Space or left click | Jump or attack | Tap slot 3 |
| Turn | Left click | Attack | Tap slot 6 or attack |
| Equip | Space | Jump | Tap slot 3 |
| Back or exit | Shift | Sneak | Tap slot 4 |

Touch controls return to slot 5 between taps. Your items stay in place and the original hotbar slot returns on exit. **Esc** closes the sign editor on Windows. Elsewhere it pauses the game. Resume and use **Back** or `/capes close`.

Your character stays in the world. Damage, a teleport or two minutes of inactivity can end the preview. If another plugin is using the camera, finish that sequence first.

## Commands and web app

| I want to… | Start here |
| --- | --- |
| See available IDs, hide a cape or restore my original | [Player commands](COMMANDS.md#player-commands) |
| Grant a custom cape or change base access | [Access and groups](COMMANDS.md#access-and-groups) |
| Open the website and create staff accounts | [Web app setup](docs/WEB_APP.md#first-login) |
| Paint a cape and send it to staff | [Creator Studio](docs/WEB_APP.md#create-and-submit-a-cape) |
| Review a design and decide who can wear it | [Submission review](docs/WEB_APP.md#review-a-submission) |
| Check the server, camera or web service | [Administration](COMMANDS.md#administration) |

The web app starts with the plugin. On the server machine, open `http://127.0.0.1:8100/admin`. For players on other devices, follow the [HTTPS setup](docs/WEB_APP.md#share-the-app-with-players).

## Compatibility

Earlier wardrobe versions were tested on Windows 26.71 and confirmed by players on **PlayStation and Xbox**. The new progression screens have been tested with simulated inputs. Physical testing on Switch, Android and iOS is still pending. Character Creator and Marketplace outfits depend on the client loading their assets.

The wardrobe uses private maps, a camera and a preview actor. It leaves the Dressing Room and store untouched and requires no JSON UI override, DDUI, ActionForm or ModalForm. Separate staff and compatibility tools use forms. The optional texture pack provides artwork for those tools. The wardrobe reads the cape pixels directly. Saved choices apply on this server only.

<details>
<summary>Upgrading from the retired 0.8.0 UI test</summary>

Set `enabled` to `true` in `plugins/oni_capes/cape-images.json` during migration. Run `capesadmin pack sync` and `capesadmin pack status`. Verify the state is `published` and `contains_ui_overrides` is `false`. Resolve any pack ownership errors. The plugin backs up its previous files under `plugins/oni_capes/cape-image-backups/`. Restart, reconnect and verify `legacy_ui_at_startup` is `false`. You can then disable publishing again.

</details>

## Development

[Open the wardrobe from another plugin](docs/studio.md#open-from-a-server-interaction) · [Packet hooks and ABI](docs/studio.md) · [Native Dressing Room investigation](docs/ui-abi.md) · [Test coverage](docs/studio.md#verification)

Run these commands from the repository root in a Python virtual environment.

```sh
python -m pip install -e ".[test]" build
python -m pytest -q
python -m build --wheel
python tools/package_release.py
```

Use a clean `dist/` directory for packaging. The script checks the wheel against the tracked source and catalogue, then creates the server ZIP and `SHA256SUMS.txt`. The [release workflow](https://github.com/TheNINJALLO/OniCapes/blob/main/.github/workflows/release.yml) runs these checks on pull requests and pushes to `main`. To publish, include `.github/releases/<version>.md` and start the commit title with `Release Oni Capes <version> for Endstone <endstone-version>`.

[MIT license](LICENSE) · [Report an issue](https://github.com/TheNINJALLO/OniCapes/issues)
