"""Oni Capes. The lazy entry point keeps protocol tools usable without Endstone."""
__version__ = "0.11.1"


def __getattr__(name):
    if name == "OniCapes":
        from .plugin import OniCapes
        return OniCapes
    raise AttributeError(name)
