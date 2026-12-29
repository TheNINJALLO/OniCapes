# Bedrock native Capes screen · protocol 2259

This document covers the original investigation of the built-in screen. The [Oni Capes wardrobe](studio.md) uses a separate 3D scene rendered by the stock game.

The Capes tab displayed its owned items and a 3D character preview without a catalogue request, UI-open message or tile-selection message on the dedicated-server connection. The only documented Dressing Room redirect carries an existing offer ID. I found no server hook that accepts a private list of capes and returns a selected ID from this screen.

## Measurements

I ran Windows BDS 1.26.71.1 with Endstone 0.11.18, an authenticated Minecraft for Windows 1.26.7101.0 client and one local test player. During measurement the pack stack was empty, Oni Capes was unloaded, and only [the trace plugin](../tools/wardrobe_trace/wardrobe_trace.py) was installed. I opened the menu from the pause screen twice. I previewed an owned cape once, then backed out without pressing Equip. No account appearance was changed.

The table covers the full interval of each marker, including idle time. The [recording](wardrobe-trace-2259.json) includes every observed packet ID, count and minimum and maximum headerless payload size. No UI packet filter was used.

| Phase | Seconds | Client → BDS | BDS → client IDs |
| --- | ---: | --- | --- |
| Idle | 7.134 | 144 × 145 | 314 |
| Inventory open and close | 24.711 | 144 × 493, **33 × 1, 47 × 1** | 13, 39, **46, 47**, 111, 123, 314, 344 |
| Pause | 12.608 | 144 × 252 | 39, 111, 314, 344 |
| Dressing Room | 24.660 | 144 × 494 | 13, 14, 39, 111, 123, 314, 344 |
| Capes tab | 14.766 | 144 × 295 | 39, 111, 314, 344 |
| Preview and back | 20.151 | 144 × 403 | 111, 314, 344 |
| Return | 18.965 | 144 × 379 | 14, 111, 314, 344 |
| Second Dressing Room open | 13.515 | 144 × 270 | 14, 111, 314, 344 |
| Second Capes tab and back | 19.568 | 144 × 392 | 14, 111, 314, 344 |
| Return | 27.112 | 144 × 542 | 111, 314, 344 |

The inventory control produced Interact 33, [ContainerOpen 46](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/container-open-packet/) and ContainerClose 47. This confirms that the observers caught both directions when a server-backed screen opened. During both Dressing Room and Capes runs, including the preview, all 1,854 client packets were [PlayerAuthInput 144](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/player-auth-input-packet/) at 93 bytes each, the same size as idle input. The other direction contained ordinary actor creation, removal, metadata, movement, sound, structure and world clock updates. See the [versioned packet list](https://mojang.github.io/bedrock-protocol-docs/1.26.71/).

This observation covers the Endstone game connection. It says nothing about separate account or Marketplace service traffic. A manual screen opening alone cannot rule out a server-initiated redirect, so I also checked the packet schemas and SDK.

## Closest documented packet

[ShowStoreOfferPacket 91 / 0x5B](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/show-store-offer-packet/) has a 17-byte game payload in this version. The game packet header is separate.

| Offset | Type | Meaning |
| ---: | --- | --- |
| 0 | uint64 | Most significant half of the offer UUID |
| 8 | uint64 | Least significant half of the offer UUID |
| 16 | uint8 | 0 MarketplaceOffer, 1 DressingRoomOffer, 2 ThirdPartyServerPage |

Redirect 1 asks the client to resolve a particular offer. The packet schema has no list of IDs, name, image, skin pixels, custom layout, form ID or submit channel. A locally generated UUID would still be interpreted as an offer reference. Sending this packet would direct the player to the real service, so the plugin does not send it.

Other nearby packets serve different purposes. [PlayerSkin 93](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/player-skin-packet/) communicates an appearance change. [ShowProfile 104](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/show-profile-packet/) references a player. [RefreshEntitlements 305](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/refresh-entitlements-packet/) has no payload. [ServerStoreInfo 346](https://mojang.github.io/bedrock-protocol-docs/1.26.71/packets/server-store-info-packet/) supplies a store identifier and name. None describes a custom native cape grid.

## Layout and C++ boundary

The [inspection report](build-check.json) compares the provided Linux archive with the installed Windows client. Both copies of `definitions/sdl_layouts/DressingRoom_Capes.json` are identical after normalizing line endings. The offline descriptor identifies `DressingRoom_Capes_Offline`, a Persona sidebar, a `GridList` and an `ItemListComponent` with zero inline items and `offline.pieceType` set to `persona_capes`. The components include Persona offer interaction, preview and appearance handling. The descriptor describes the local offline layout. The trace cannot establish the exact online source of owned items.

The matching Endstone 0.11.18 source has the following declarations under `src/`.

| Source | Verified detail |
| --- | --- |
| `bedrock/network/packet.h` | `MinecraftPacketIds::ShowStoreOffer = 91`. Base `Packet` size assertion is 48 bytes on both platforms. |
| `bedrock/forward.h` | `ShowStoreOfferRedirectType` has an unsigned char underlying type. |
| `bedrock/network/net_event_callback.h` | `virtual void onStoreOfferReceive(ShowStoreOfferRedirectType, const std::string &) = 0` has no catalogue or selection argument. |
| `endstone/core/network/batched_network_peer.cpp` | Outgoing and incoming events split the packet ID from the payload at the game packet header. The trace uses the Python bindings to these C++ events. |
| `endstone/core/player.cpp` | `EndstonePlayer::sendPacket(int, std::string_view) const` wraps the ID and payload in a DataPacket and sends through the player. |

The base object size and C++ string parameter describe native declarations. They cannot be used as serialized offsets for an offer packet. No client vtable slot or arbitrary Persona injection ABI was established. A server-side C++ plugin still needs a corresponding client handler. Supporting the requested custom screen would require a separate client implementation with access to the screen and a way to communicate selections to Oni.

## Reproducing the check

1. Run the inspection script with Python 3.11 or later. The client and SDK arguments are optional. The script never launches the supplied executable.

```sh
python tools/inspect_ui.py "bedrock-server-1.26.71.1 (1).zip" --client "<Minecraft installation root>" --sdk "<Endstone 0.11.18 source root>"
```

2. On an isolated Endstone server with a single test player, install only `endstone_oni_wardrobe_trace-0.1.0-py3-none-any.whl`. Use the server console and run `wardtrace idle`. Run `wardtrace inventory` before opening and closing inventory. Then mark `wardtrace pause_menu`, `wardtrace dressing_room`, `wardtrace capes_tab`, and `wardtrace cape_preview` immediately before each action.
3. Use `wardtrace stop` to finalize `plugins/oni_wardrobe_trace/trace.json`. Copy that file before starting a new run. The recorder allows 64 phases per run and 180 seconds per phase. Markers are local console commands. The observer records server-wide packet metadata, so keep the server isolated.

The supplied Linux BDS was inspected statically. The live server executable was the matching Windows build with SHA-256 `b291c6ad67f821e3fedef46a0b6f11a18c9168de7b4f321c7db8d69ad3680cd0`.
