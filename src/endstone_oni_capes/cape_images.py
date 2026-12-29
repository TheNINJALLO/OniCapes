"""Original cape pixels -> texture-only resource pack and native image references.

No UI, entity, animation, or screen definitions are emitted. Resource-pack image
availability is a startup snapshot, not a claim that a client accepted a download.
All world writes are staged, ownership checked, backed up and scoped to one UUID.
"""
from __future__ import annotations
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from threading import Event, RLock, Thread
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5
import json
import os
import shutil
import struct
import tempfile
import zlib

from .cape_faces import face_rgba
from .pack_retirement import no_link, read_index, selected_world
from .storage import atomic_json, read_json

PACK_ID = str(uuid5(NAMESPACE_URL, 'oninetwork:tk-capes:native-images:v1'))
MODULE_ID = str(uuid5(NAMESPACE_URL, 'oninetwork:tk-capes:native-images:resources:v1'))
OWNER = 'oninetwork.tk-cape-images.v1'
FOLDER = 'TK_Cape_Images'
REVISION = 1
PREFIX = 'textures/tk_cape_images/'
DEFAULTS = {'version': 1, 'enabled': True, 'auto_sync': True, 'server_root': ''}
KINDS = ('icon', 'outer', 'inner', 'both')


def png(width: int, height: int, pixels: bytes) -> bytes:
    if type(width) is not int or type(height) is not int or not 1 <= width <= 1024 or not 1 <= height <= 1024 or len(pixels) != width * height * 4:
        raise ValueError('Invalid preview image dimensions')
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    rows = b''.join(b'\0' + pixels[y*width*4:(y+1)*width*4] for y in range(height))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(rows, 6)) + chunk(b'IEND', b'')


def artwork(rgba: bytes) -> dict[str, bytes]:
    """Exact nearest-neighbour face crops. Wearable pixels are never altered."""
    faces = {kind: face_rgba(rgba, kind) for kind in ('outer', 'inner')}
    def canvas(width, height, placements, scale):
        # Transparent padding preserves the user's art and native theme.
        out = bytearray(width * height * 4)
        for kind, x, y in placements:
            source = faces[kind]
            for row in range(16):
                wide = b''.join(source[(row*10+col)*4:(row*10+col+1)*4] * scale for col in range(10))
                for subrow in range(scale):
                    offset = ((y + row*scale + subrow)*width + x)*4
                    out[offset:offset+len(wide)] = wide
        return png(width, height, bytes(out))
    return {
        'icon': canvas(128, 128, [('outer', 29, 8)], 7),
        'outer': canvas(128, 192, [('outer', 9, 8)], 11),
        'inner': canvas(128, 192, [('inner', 9, 8)], 11),
        'both': canvas(256, 192, [('outer', 9, 8), ('inner', 137, 8)], 11),
    }


def _json(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def load_config(root):
    path = no_link(root / 'cape-images.json')
    if not path.exists():
        atomic_json(path, DEFAULTS)
    supplied = read_json(path, 16384)
    # 0.8.0 wrote two UI options. Accept existing configs without ever
    # re-enabling the old screen or its packet listener.
    if isinstance(supplied, dict):
        supplied.pop('wardrobe_ui', None)
        supplied.pop('trace_forms', None)
    if not isinstance(supplied, dict) or supplied.keys() - DEFAULTS.keys():
        raise ValueError('Unknown cape-images.json settings')
    settings = DEFAULTS | supplied
    if type(settings['version']) is not int or settings['version'] != 1:
        raise ValueError('Unsupported cape-images.json version')
    for key in ('enabled', 'auto_sync'):
        if type(settings[key]) is not bool:
            raise ValueError(key + ' must be boolean')
    if not isinstance(settings['server_root'], str):
        raise ValueError('server_root must be text')
    return settings


def _version(value):
    if not isinstance(value, list) or len(value) != 3 or any(type(v) is not int or v < 0 or v >= 2147483647 for v in value):
        raise ValueError('Invalid cape image pack version')
    return value


def image_paths(digest):
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('Invalid cape image digest')
    return {kind: PREFIX + digest + '_' + kind + '.png' for kind in KINDS}


class CapeImages:
    """Publish only the original artwork for existing image consumers."""
    def __init__(self, root, cape_getter, retirement=None, *, start=True):
        self.root = Path(root)
        self.get_capes = cape_getter
        self.retirement = retirement
        self.lock = RLock()
        self.write_lock = RLock()
        self.changed = Event()
        self.stopping = Event()
        self.thread = None
        self.active = set()
        self.startup_version = None
        self.settings = load_config(self.root)
        self.status = {'state': 'waiting', 'pack_id': PACK_ID, 'version': None,
                       'contains_ui_overrides': False, 'requires_resource_pack_for_images': True,
                       'requires_resource_pack': True, 'menu': 'artwork_only',
                       'legacy_ui_at_startup': False,
                       'images_at_startup': 0, 'restart_required': False, 'error': ''}
        try:
            _, world, target, index = self._locations()
            marker = self._owned(target) if target.exists() else None
            _, rows = read_index(index) if index.exists() else (None, [])
            entries = [row for row in rows if row['pack_id'].lower() == PACK_ID]
            if marker and entries and (target / 'ui/server_form.json').is_file():
                self.status.update(legacy_ui_at_startup=True, contains_ui_overrides=True)
                if not self.settings['enabled'] or not self.settings['auto_sync']:
                    self.status['error'] = ('An old Oni UI is still indexed. Enable cape images, run '
                                            'capesadmin pack sync, restart and reconnect.')
            if marker and self.settings['enabled'] and len(entries) == 1 and entries[0]['version'] == marker['version']:
                for digest in marker['digests']:
                    paths = image_paths(digest)
                    if all(no_link(target / name).is_file() and sha256((target / name).read_bytes()).hexdigest() == marker['files'].get(name) for name in paths.values()):
                        self.active.add(digest)
                self.startup_version = marker['version'][:]
                self.status.update(version=marker['version'], images_at_startup=len(self.active), world=world.name)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.status.update(state='needs_attention', error=str(exc)[:400])
        if not self.settings['enabled']:
            self.status.update(state='disabled', requires_resource_pack=False)
        if start:
            self.thread = Thread(target=self._work, name='TK-cape-images', daemon=True)
            self.thread.start()
            if self.settings['enabled'] and self.settings['auto_sync']:
                self.request()

    def _locations(self):
        settings = dict(self.settings)
        if not settings['server_root']:
            legacy = self.root / 'world-pack.json'
            if legacy.exists():
                settings['server_root'] = read_json(no_link(legacy), 16384).get('server_root', '')
        server, world = selected_world(self.root, settings)
        parent = no_link(world / 'resource_packs')
        target = no_link(parent / FOLDER)
        index = no_link(world / 'world_resource_packs.json')
        # Refuse duplicate folders/zipped copies of this exact pack UUID.
        for location in (server / 'resource_packs', parent):
            no_link(location)
            if not location.is_dir(): continue
            for item in location.iterdir():
                no_link(item)
                if item == target: continue
                manifest = item / 'manifest.json'
                if item.is_dir() and manifest.is_file():
                    try: other = read_json(no_link(manifest), 65536)
                    except (OSError, ValueError): continue
                    if isinstance(other, dict) and isinstance(other.get('header'), dict) and str(other['header'].get('uuid', '')).lower() == PACK_ID:
                        raise ValueError('Duplicate TK Cape Images pack: ' + str(item))
                elif item.is_file() and item.suffix.lower() in ('.mcpack', '.zip'):
                    from zipfile import ZipFile, BadZipFile
                    try:
                        with ZipFile(item) as z:
                            if z.getinfo('manifest.json').file_size > 65536: continue
                            other = json.loads(z.read('manifest.json'))
                        if isinstance(other, dict) and isinstance(other.get('header'), dict) and str(other['header'].get('uuid', '')).lower() == PACK_ID:
                            raise ValueError('Remove the duplicate archived TK Cape Images pack: ' + str(item))
                    except (BadZipFile, KeyError, json.JSONDecodeError): pass
        return server, world, target, index

    @staticmethod
    def _owned(target):
        no_link(target)
        manifest = read_json(no_link(target / 'manifest.json'), 65536)
        marker = read_json(no_link(target / 'tk_cape_images.json'), 2 * 1024 * 1024)
        if not isinstance(manifest, dict) or not isinstance(manifest.get('header'), dict) or not isinstance(marker, dict):
            raise ValueError('Malformed cape image pack manifest or ownership marker')
        if manifest.get('header', {}).get('uuid') != PACK_ID or marker.get('owner') != OWNER or marker.get('revision') != REVISION:
            raise ValueError('Cape image folder ownership does not match; nothing overwritten')
        version = _version(manifest['header']['version'])
        if marker.get('version') != version or manifest.get('modules') != [{'type': 'resources', 'uuid': MODULE_ID, 'version': version}]:
            raise ValueError('Cape image pack versions do not match')
        digests = marker.get('digests')
        if not isinstance(digests, list) or len(digests) > 2048 or not isinstance(marker.get('files'), dict):
            raise ValueError('Invalid image inventory')
        for digest in digests: image_paths(digest)
        for path in target.rglob('*'): no_link(path)
        return marker

    def snapshot(self):
        with self.lock: result = deepcopy(self.status)
        if self.retirement:
            old = self.retirement.snapshot()
            result['legacy_cleanup'] = old
            result['cleanup_state'] = old.get('cleanup_state')
        return result

    def describe(self, cape):
        if cape is None: return {'ready': False, 'message': 'Cape unavailable.'}
        if not self.settings['enabled']:
            return {'ready': False, 'message': 'Cape images are disabled by the server.'}
        digest = cape.pixels.digest
        if digest not in self.active:
            return {'ready': False, 'message': 'Image pending: staff must publish the artwork pack, restart, then reconnect to download it.'}
        return {'ready': True, 'pack': PACK_ID, **image_paths(digest),
                'message': 'Artwork only. Outer face is left; inner face is right.'}

    def request(self):
        if self.settings['enabled'] and self.settings['auto_sync'] and not self.stopping.is_set():
            self.changed.set()
        return None

    def _work(self):
        while not self.stopping.is_set():
            if not self.changed.wait(0.5): continue
            self.changed.clear()
            if self.stopping.wait(0.3): return  # Coalesce approval/edit bursts.
            self.sync_now()

    def sync_now(self):
        with self.write_lock:
            try:
                self.settings = load_config(self.root)
                if not self.settings['enabled']:
                    with self.lock: self.status.update(state='disabled', error='', requires_resource_pack=False)
                    return self.snapshot()
                result = self._publish()
                with self.lock: self.status.update(result)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                with self.lock: self.status.update(state='needs_attention', error=str(exc)[:400])
            return self.snapshot()

    def _publish(self):
        server, world, target, index = self._locations()
        old = self._owned(target) if target.exists() else None
        before, rows = read_index(index) if index.exists() else (None, [])
        ours = [row for row in rows if row['pack_id'].lower() == PACK_ID]
        if len(ours) > 1: raise ValueError('Duplicate image pack index entries')
        if not old and ours: raise ValueError('Image pack is indexed but missing; restore it before automatic publication')
        if old and ours and ours[0]['version'] != old['version']:
            raise ValueError('Image manifest/index versions disagree; restore their matched backup')
        capes = self.get_capes()
        if not isinstance(capes, dict) or not 1 <= len(capes) <= 2048:
            raise ValueError('Invalid cape snapshot')
        unique = {cape.pixels.digest: cape.pixels.rgba for cape in capes.values() if cape.enabled}
        content = {}
        for digest, pixels in sorted(unique.items()):
            if sha256(pixels).hexdigest() != digest: raise ValueError('Cape digest does not match image data')
            paths = image_paths(digest)
            content.update({paths[k]: v for k, v in artwork(pixels).items()})
        # No player identities, private cape IDs, names, or entitlement data in client pack.
        icon_pixels = bytearray(64 * 32 * 4)
        for y in range(1, 17):
            for x in range(1, 11):
                off = (y*64 + x)*4
                icon_pixels[off:off+4] = bytes((210, 174, 83, 255) if x in (1,10) or y in (1,16) else (27,39,59,255))
        content['pack_icon.png'] = artwork(bytes(icon_pixels))['icon']
        hashes = {name: sha256(raw).hexdigest() for name, raw in content.items()}
        signature = sha256(_json({'revision': REVISION, 'files': hashes})).hexdigest()
        integrity = bool(old and old.get('signature') == signature)
        if integrity:
            expected = set(content) | {'manifest.json', 'tk_cape_images.json'}
            actual = {p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file()}
            integrity = actual == expected and all((target/name).is_file() and sha256((target/name).read_bytes()).hexdigest() == checksum for name, checksum in hashes.items())
        version = old['version'][:] if old else [1, 0, 0]
        if old and not integrity: version[2] += 1
        _version(version)
        new_rows = [{**row, 'version': version} if row['pack_id'].lower() == PACK_ID else row for row in rows]
        if not ours: new_rows.append({'pack_id': PACK_ID, 'version': version})
        index_changed = new_rows != rows
        pack_changed = not integrity
        result = {'state': 'published', 'world': world.name, 'pack_id': PACK_ID, 'version': version,
                  'cape_count': len(unique), 'image_count': len(unique)*4, 'contains_ui_overrides': False,
                  'requires_resource_pack': True, 'requires_resource_pack_for_images': True,
                  'images_at_startup': len(self.active), 'pending_images': len(set(unique)-self.active),
                  'restart_required': bool(pack_changed or index_changed or version != self.startup_version or set(unique)-self.active),
                  'changed': pack_changed or index_changed, 'error': ''}
        if not result['changed']: return result
        backup = no_link(self.root / 'cape-image-backups' / uuid4().hex)
        # Never let a backing directory be created under active pack roots.
        for folder in (server/'resource_packs', world/'resource_packs', server/'behavior_packs', world/'behavior_packs'):
            if folder == backup or folder in backup.parents: raise ValueError('Unsafe backup location')
        backup.mkdir(parents=True, mode=0o700)
        if before is not None: (backup/'world_resource_packs.json.before').write_bytes(before)
        atomic_json(backup/'journal.json', {'pack_id': PACK_ID, 'target': str(target), 'index': str(index), 'old_version': old['version'] if old else None, 'new_version': version, 'state': 'prepared'})
        content['manifest.json'] = _json({'format_version': 2, 'header': {'name': 'TK Cape Images', 'description': 'Cape artwork for native menus only. No custom UI or screen overrides.', 'uuid': PACK_ID, 'version': version, 'min_engine_version': [1,26,52]}, 'modules': [{'type':'resources', 'uuid':MODULE_ID, 'version':version}]})
        content['tk_cape_images.json'] = _json({'owner': OWNER, 'revision': REVISION, 'version': version, 'signature': signature, 'digests': sorted(unique), 'files': hashes})
        target.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix='.tk-images-', dir=self.root))
        moved = installed = False
        written_index = None
        try:
            for name, raw in content.items():
                path = stage/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(raw)
            current = index.read_bytes() if index.exists() else None
            if current != before: raise ValueError('World pack index changed concurrently; retry publication')
            if target.exists():
                shutil.move(str(target), str(backup/'previous_pack')); moved = True
            shutil.move(str(stage), str(target)); installed = True
            # Check again so a concurrently changed world index is not overwritten.
            if (index.read_bytes() if index.exists() else None) != before:
                raise ValueError('World pack index changed while staging; restored previous image pack')
            if index_changed:
                atomic_json(index, new_rows); written_index = index.read_bytes()
            atomic_json(backup/'result.json', {**result, 'state': 'complete'})
        except Exception:
            if installed and target.exists(): shutil.rmtree(target)
            if moved: shutil.move(str(backup/'previous_pack'), str(target))
            if written_index is not None and index.exists() and index.read_bytes() == written_index:
                if before is None: index.unlink()
                else:
                    fd, temp = tempfile.mkstemp(prefix=".tk-image-restore-", dir=index.parent)
                    try:
                        with os.fdopen(fd, "wb") as stream:
                            stream.write(before); stream.flush(); os.fsync(stream.fileno())
                        os.replace(temp, index)
                    finally:
                        if os.path.exists(temp): os.unlink(temp)
            raise
        finally:
            if stage.exists(): shutil.rmtree(stage)
        result['backup'] = str(backup)
        return result

    def cleanup(self):
        # Retiring the old JSON pack must never retire this new images-only pack.
        return self.retirement.cleanup() if self.retirement else None

    def stop(self):
        self.stopping.set(); self.changed.set()
        if self.thread: self.thread.join(timeout=10)
