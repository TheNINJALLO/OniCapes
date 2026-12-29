"""Release target, separate from exact-build native instrumentation offsets."""
from importlib.metadata import PackageNotFoundError, version

TARGET_MINECRAFT = "1.26.71.1"
TARGET_ENDSTONE = "0.11.18"
API_VERSION = "0.11"
PROTOCOL = 2259

def current_pair(server):
    import re
    mc = str(getattr(server, "minecraft_version", ""))
    sdk = str(getattr(server, "version", ""))
    return bool(re.fullmatch(r"(?:1\.)?26\.71(?:\.1)?",mc) and sdk == TARGET_ENDSTONE
                and getattr(server, "protocol_version", None) == PROTOCOL)


def runtime_info(server, *, selected_codec=PROTOCOL):
    try:
        installed = version("endstone")
    except PackageNotFoundError:
        installed = "unavailable"
    selected = selected_codec if (selected_codec in (2193, 2225) or (selected_codec == PROTOCOL and current_pair(server))) and int(server.protocol_version) == selected_codec else None
    return {"target_minecraft": TARGET_MINECRAFT, "target_endstone": TARGET_ENDSTONE,
            "api_version": API_VERSION, "minecraft": str(server.minecraft_version),
            "endstone": installed, "protocol": int(server.protocol_version),
            "required_protocol": PROTOCOL, "selected_codec": selected,
            "experimental_2225": selected == 2225, "packet_gate": selected is not None,
            "native_hook_required": False}


def select_codec(root, server_protocol, server=None):
    """Startup-only staging opt-in. No file is created or rewritten."""
    import json
    from pathlib import Path
    if type(server_protocol) is not int:
        return None
    if server_protocol == PROTOCOL:
        return PROTOCOL if current_pair(server) else None
    if server_protocol == 2193:
        return 2193
    if server_protocol != 2225:
        return None
    path = Path(root) / 'protocol-staging.json'
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
            return None
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if (type(data) is dict and data.get('experimental_protocol_2225') is True
            and data.get('disposable_staging_only') is True):
        return 2225
    return None
