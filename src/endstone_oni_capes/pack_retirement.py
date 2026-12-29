"""Retire only this plugin's legacy pack. Never generate a new resource pack.

The stable owned UUID and owner marker are checked before moving a directory.
Index/config originals are preserved byte-for-byte outside active pack roots.
Unknown folders, symlinks, corrupt files and concurrent edits are not overwritten.
This runs at enable or an explicit admin cleanup, not per approval or on a worker.
"""
from __future__ import annotations
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
from threading import RLock
from uuid import UUID, uuid4, uuid5, NAMESPACE_URL

from .storage import atomic_json, read_json

PACK_UUID = str(uuid5(NAMESPACE_URL, 'oninetwork:tk-capes:managed-catalogue:v1'))
PACK_NAME = 'TK_Capes_Catalogue'


def no_link(path):
    path = Path(path).absolute()
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError('Refusing a symlink path during legacy pack cleanup')
    return path


def selected_world(data_root, config):
    explicit = config.get('server_root', '')
    if not isinstance(explicit, str) or len(explicit) > 1024:
        raise ValueError('Invalid server_root in world-pack.json')
    if explicit:
        if not Path(explicit).is_absolute():
            raise ValueError('server_root must be an absolute path')
        candidates = [Path(explicit)]
    else:
        cwd = Path.cwd()
        possible = [cwd, cwd / 'bedrock_server', *list(Path(data_root).absolute().parents)[:6]]
        candidates = list(dict.fromkeys(p for p in possible if (p / 'server.properties').is_file()))
        if len(candidates) != 1:
            raise ValueError('Cannot uniquely locate server.properties; set server_root in world-pack.json and run capesadmin pack cleanup')
    root = no_link(candidates[0])
    prop = no_link(root / 'server.properties')
    if prop.stat().st_size > 65536:
        raise ValueError('server.properties exceeds 64 KiB')
    name = None
    for raw in prop.read_text(encoding='utf-8-sig').splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = (part.strip() for part in line.split('=', 1))
        if key == 'level-name':
            if name is not None:
                raise ValueError('Duplicate level-name in server.properties')
            name = value
    name = 'Bedrock level' if name is None else name
    if not name or name in ('.', '..') or any(c in name for c in '/\\:\0') or any(ord(c) < 32 for c in name):
        raise ValueError('level-name must name one world folder')
    world = no_link(root / 'worlds' / name)
    if not world.is_dir():
        raise ValueError('The selected world folder does not exist')
    return root, world


def read_index(path):
    raw = no_link(path).read_bytes()
    if len(raw) > 4 * 1024 * 1024:
        raise ValueError('world_resource_packs.json is too large')
    rows = json.loads(raw)
    if not isinstance(rows, list) or len(rows) > 4096:
        raise ValueError('World resource-pack index must be an array')
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('pack_id'), str):
            raise ValueError('Invalid world resource-pack entry')
        UUID(row['pack_id'])
        version = row.get('version')
        if not isinstance(version, list) or len(version) != 3 or any(type(v) is not int or v < 0 for v in version):
            raise ValueError('Invalid world resource-pack version')
    return raw, rows


def _owned_pack(path):
    """Require the exact manifest UUID AND plugin build-owner marker."""
    no_link(path)
    manifest = read_json(no_link(path / 'manifest.json'), 65536)
    marker = read_json(no_link(path / 'tk_capes_build.json'), 1024 * 1024)
    if manifest.get('header', {}).get('uuid', '').lower() != PACK_UUID or marker.get('owner') != PACK_UUID:
        raise ValueError('Legacy pack ownership did not match; directory left untouched')
    for child in path.rglob('*'):
        if child.is_symlink():
            raise ValueError('Legacy pack contains a symlink; directory left untouched')


class PackFreeMode:
    """Read-only backend status plus a narrowly scoped upgrade cleanup.

    request/stop intentionally do nothing. Existing approval code can notify this
    object without creating files, bumping pack versions, or starting threads.
    """
    def __init__(self, root):
        self.root = Path(root)
        self.lock = RLock()
        self.status = {'state': 'pack_free', 'requires_resource_pack': False,
                       'menu': 'native', 'cleanup_state': 'not_run', 'error': ''}
        self.cleanup()

    def snapshot(self):
        with self.lock:
            return deepcopy(self.status)

    def request(self):
        # Approval and access changes have no resource-pack work.
        return None

    def stop(self):
        return None

    def cleanup(self):
        with self.lock:
            try:
                self._cleanup()
            except (OSError, ValueError, TypeError, KeyError) as exc:
                self.status.update(cleanup_state='needs_attention', error=str(exc)[:500])
            return self.snapshot()

    def _cleanup(self):
        self.status.update(error='')
        config_path = no_link(self.root / 'world-pack.json')
        # A new installation does not create a world-pack config just to turn it off.
        config = read_json(config_path, 16384) if config_path.exists() else {}
        if not isinstance(config, dict):
            raise ValueError('Legacy world-pack.json must be an object')
        try:
            server, world = selected_world(self.root, config)
        except (ValueError, OSError):
            if not config_path.exists():
                self.status.update(cleanup_state='not_needed', message='No legacy publisher configuration; no world files changed.')
                return
            raise
        self.status['world'] = str(world)
        index_path = no_link(world / 'world_resource_packs.json')
        before, rows = read_index(index_path) if index_path.exists() else (None, [])
        keep = [row for row in rows if row['pack_id'].lower() != PACK_UUID]
        removed = len(rows) - len(keep)
        # Publisher historically used a world-local directory; also check exact
        # named copies in the server pack root. Never scan/delete arbitrary packs.
        candidates = []
        for parent in (world / 'resource_packs', server / 'resource_packs'):
            for name in (PACK_NAME, '.' + PACK_NAME + '.previous'):
                path = no_link(parent / name)
                if path.exists():
                    if not path.is_dir():
                        raise ValueError('Expected a legacy pack directory, found another file')
                    _owned_pack(path)
                    candidates.append(path)
        config_changed = bool(config_path.exists() and (config.get('enabled') is not False or config.get('auto_menu_icons') is not False))
        if not removed and not candidates and not config_changed:
            self.status.update(cleanup_state='complete', removed_entries=0,
                               message='No active managed cape pack; no resource pack required.')
            return
        # Backups are outside every active pack discovery root and are never reused.
        archive_root = no_link(self.root / 'retired-resource-packs')
        for active in (server / 'resource_packs', world / 'resource_packs', server / 'behavior_packs', world / 'behavior_packs'):
            if archive_root == active or active in archive_root.parents:
                raise ValueError('Plugin backup folder lies inside an active pack directory; use offline cleanup')
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid4().hex[:8]
        backup = no_link(archive_root / stamp)
        backup.mkdir(parents=True, exist_ok=False)
        if before is not None:
            (backup / 'world_resource_packs.json.before').write_bytes(before)
        config_before = config_path.read_bytes() if config_path.exists() else None
        if config_before is not None:
            (backup / 'world-pack.json.before').write_bytes(config_before)
        plan = {'version': 1, 'world': str(world), 'pack_uuid': PACK_UUID,
                'index': str(index_path), 'moves': [], 'status': 'prepared'}
        for i, path in enumerate(candidates):
            plan['moves'].append({'from': str(path), 'to': str(backup / ('pack-' + str(i)))})
        atomic_json(backup / 'cleanup.json', plan)
        # Detach the known UUID first. If interrupted later, the pack remains
        # unreferenced, with originals and journal retained for an admin to inspect.
        if removed:
            if index_path.read_bytes() != before:
                raise ValueError('World pack index changed during cleanup; retry after reviewing it')
            atomic_json(index_path, keep)
        try:
            for move in plan['moves']:
                # os.replace is atomic on the same filesystem. Never recursively
                # delete the pack after a copy, or overwrite any backup destination.
                os.replace(move['from'], move['to'])
            if config_before is not None:
                if config_path.read_bytes() != config_before:
                    raise ValueError('Legacy config changed during cleanup; originals are backed up')
                updated = dict(config, enabled=False, auto_menu_icons=False)
                atomic_json(config_path, updated)
            plan['status'] = 'complete'
        except (OSError, ValueError):
            plan['status'] = 'partial; active index detached where applicable; inspect moves before retrying'
            atomic_json(backup / 'cleanup.json', plan)
            self.status['backup'] = str(backup)
            raise
        atomic_json(backup / 'cleanup.json', plan)
        self.status.update(cleanup_state='complete', removed_entries=removed, backup=str(backup),
                           message='Legacy cape pack retired. Restart and reconnect once to unload already loaded client assets.')
