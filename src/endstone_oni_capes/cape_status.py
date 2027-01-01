"""Read-only entitlement and appearance-safety checks for native menu actions.

No helper grants access, clears a fault, previews a model, or sends packets.
"""
from __future__ import annotations

from dataclasses import dataclass

from .runtime_compat import PROTOCOL, TARGET_ENDSTONE, TARGET_MINECRAFT


@dataclass(frozen=True)
class Blocker:
    code: str
    label: str
    message: str

    def __str__(self) -> str:
        return f"[{self.code}] {self.message}"


def access_blocker(p, player, key: str) -> Blocker | None:
    """Explain only the current player's entitlement; no other identities leak."""
    if not player.has_permission('oni_capes.use'):
        return Blocker('use_permission', 'Use permission denied',
                       'You do not have permission to use capes (oni_capes.use).')
    cape = p.capes.get(key)
    if cape is None:
        return Blocker('cape_unavailable', 'Cape unavailable',
                       'That cape is unavailable or was removed. Select another cape.')
    if not cape.enabled:
        return Blocker('cape_disabled', 'Disabled by staff',
                       'This cape is disabled by staff. A grant or operator status does not bypass that setting.')
    with p.manager.lock:
        denied = key in p.manager.state['denies'].get(p._identity(player), ())
    if denied:
        return Blocker('cape_denied', 'Blocked by staff',
                       'Staff explicitly blocked your access to this cape. Ask staff to review the block.')
    if not p._allowed(player, cape):
        return Blocker('cape_locked', 'Access required',
                       'This cape is locked for your account. Check Progression in the wardrobe or ask staff about access.')
    return None


def runtime_blocker(p, *, allow_paused: bool = False) -> Blocker | None:
    if not p._running or not p._ready:
        return Blocker('plugin_not_ready', 'Plugin not ready',
                       'Cape updates are unavailable because the plugin is not ready. Ask staff to check startup logs.')
    if not p._protocol_ok or p._protocol != getattr(p, "_codec_protocol", PROTOCOL):
        return Blocker('protocol_mismatch', 'Protocol mismatch',
                       f'Packet writes disabled: server protocol {p._protocol}; check Bedrock {TARGET_MINECRAFT}, Endstone {TARGET_ENDSTONE} and protocol {PROTOCOL}. '
                       'Ask staff for a matching plugin build. No access grant bypasses this check.')
    if p.engine.fault:
        return Blocker('appearance_fault', 'Appearance safety stop',
                       'Appearance updates are stopped after a packet error, not a missing cape grant. '
                       'Ask an admin to run /capesadmin report and inspect /capesadmin status before retrying.')
    if p.engine.paused and not allow_paused:
        return Blocker('appearance_paused', 'Cape updates paused',
                       'Cape overrides are currently paused by the server. This is not a cape lock. '
                       'An admin can check /capesadmin status and resume with /capesadmin on when appropriate.')
    return None


def selection_blocker(p, player, key: str | None) -> Blocker | None:
    """Wearing retains safety/access gates, but never depends on preview state."""
    if not player.has_permission('oni_capes.use'):
        return Blocker('use_permission', 'Use permission denied',
                       'You do not have permission to use capes (oni_capes.use).')
    if key not in (None, 'none'):
        problem = access_blocker(p, player, key)
        if problem:
            return problem
    return runtime_blocker(p, allow_paused=key is None)
