"""Read-only evidence for the Bedrock Persona page and Endstone packet boundary.

Run with Python 3.11+ and a local BDS archive. The optional client and SDK
arguments refer to installation and source roots respectively. No files are
extracted and the executable is never run.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile


LAYOUT = "definitions/sdl_layouts/DressingRoom_Capes.json"
PACKETS = {
    "ShowStoreOffer": "ShowStoreOfferPacket",
    "ShowProfile": "ShowProfilePacket",
    "PlayerSkin": "PlayerSkinPacket",
    "PlayerAuthInputPacket": "PlayerAuthInputPacket",
    "ContainerOpen": "ContainerOpenPacket",
    "ContainerClose": "ContainerClosePacket",
    "RefreshEntitlementsPacket": "RefreshEntitlementsPacket",
    "ServerStoreInfo": "ServerStoreInfoPacket",
    "ShowModalForm": "ModalFormRequestPacket",
    "ModalFormResponse": "ModalFormResponsePacket",
    "ClientboundCloseScreen": "ClientboundCloseFormPacket",
    **{name: name + "Packet" for name in (
        "ClientboundDataStore", "ServerboundDataStore", "ClientboundDataDrivenUIShowScreen",
        "ClientboundDataDrivenUICloseScreen", "ClientboundDataDrivenUIReload",
        "ServerboundDataDrivenScreenClosed",
    )},
}


def inspect_sdk(root):
    network = root / "src/bedrock/network"
    packet = (network / "packet.h").read_text(encoding="utf8")
    callback = (network / "net_event_callback.h").read_text(encoding="utf8")
    ids = {name: int(number) for name, number in re.findall(r"^\s*(\w+)\s*=\s*(\d+),", packet, re.M)}
    sizes = re.findall(r"BEDROCK_STATIC_ASSERT_SIZE\((\w+), (\d+), (\d+)\)", packet)
    return {
        "packet_ids": {name: ids[key] for key, name in PACKETS.items()},
        "wardrobe_named_packet_ids": {name: n for name, n in ids.items()
                                       if re.search("wardrobe|dressingroom|persona|cape", name, re.I)},
        "offer_callback": next(line.strip() for line in callback.splitlines() if "onStoreOfferReceive" in line),
        "sdk_size_assertions_bytes": {name: {"windows": int(w), "linux": int(l)}
                                      for name, w, l in sizes if name == "Packet"},
    }


def inspect_client(root, layout):
    data = root / "data"
    return {
        "same_persona_layout": layout == json.loads((data / LAYOUT).read_bytes()),
        "layout_sha256": hashlib.sha256((data / LAYOUT).read_bytes()).hexdigest(),
    }


def inspect_server(path):
    with ZipFile(path) as server:
        filename = "bedrock_server" if "bedrock_server" in server.namelist() else "bedrock_server.exe"
        raw = server.read(LAYOUT)
        layout = json.loads(raw)
        binary = server.read(filename)
    page = layout["result"]
    rows = page["layout"][0]["rows"]
    grid = next(row for row in rows if row["controlId"] == "GridList")
    items = next(item for item in grid["components"] if item["$type"] == "ItemListComponent")
    report = {
        "executable": filename, "sha256": hashlib.sha256(binary).hexdigest(),
        "bytes": len(binary), "layout_path": LAYOUT, "layout_sha256": hashlib.sha256(raw).hexdigest(),
        "page_id": page["pageId"],
        "sidebar": page["sidebarLayoutType"], "controls": [row["controlId"] for row in rows],
        "components": [c["$type"] for row in rows for c in row["components"]],
        "offline_piece_type": items["offline"]["pieceType"], "inline_items": len(items["items"]),
        "packet_names_found": [name for name in PACKETS.values() if name.encode() in binary],
        "page_id_literal_in_executable": page["pageId"].encode() in binary,
    }
    return report, layout


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server_zip", type=Path)
    parser.add_argument("--client", type=Path)
    parser.add_argument("--sdk", type=Path)
    args = parser.parse_args()
    result, layout = inspect_server(args.server_zip)
    if args.client:
        result["client"] = inspect_client(args.client, layout)
    if args.sdk:
        result["endstone"] = inspect_sdk(args.sdk)
    print(json.dumps(result, indent=2))
