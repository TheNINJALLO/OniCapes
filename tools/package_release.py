"""Check the wheel built with python -m build --wheel and package it for servers."""
from hashlib import sha256
import json
from pathlib import Path
import re
from subprocess import check_output
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def check_wheel(wheel, version, sources):
    metadata = f"endstone_oni_capes-{version}.dist-info/"
    with ZipFile(wheel) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or archive.testzip() is not None:
            raise ValueError("Duplicate or corrupt wheel entries")
        if {n for n in names if not n.startswith(metadata)} != sources:
            raise ValueError("Wheel contents differ from the tracked plugin files")
        for name in sources:
            if archive.read(name) != (ROOT / "src" / name).read_bytes():
                raise ValueError(f"Wheel contains stale data in {name}")
        if b"oni-capes = endstone_oni_capes:OniCapes" not in archive.read(metadata + "entry_points.txt"):
            raise ValueError("Missing Endstone plugin entry point")
        capes = json.loads(archive.read("endstone_oni_capes/assets/catalogue.json"))["capes"]
        textures = {Path(n).stem for n in names if "/assets/capes/" in n}
        if len(capes) != 300 or len(textures) != 300 or {c["id"] for c in capes} != textures:
            raise ValueError("Expected 300 matching catalogue entries and cape textures")


def main():
    wheel, = DIST.glob("*.whl")
    match = re.fullmatch(r"endstone_oni_capes-(\d+\.\d+\.\d+)-py3-none-any\.whl", wheel.name)
    if not match:
        raise ValueError(f"Unexpected release wheel {wheel.name}")
    version = match[1]
    tracked = check_output(["git", "ls-files"], cwd=ROOT, text=True).splitlines()
    check_wheel(wheel, version, {p[4:] for p in tracked if p.startswith("src/")})

    bundle = DIST / f"OniCapes-{version}.zip"
    online = f"https://github.com/TheNINJALLO/OniCapes/blob/v{version}/"
    with ZipFile(bundle, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        archive.write(wheel, "plugins/" + wheel.name)
        for name in tracked:
            if name == "LICENSE":
                archive.write(ROOT / name, name)
            elif name in {"README.md", "COMMANDS.md"} or (name.startswith("docs/") and name.endswith(".md")):
                # Developer references point to source files outside the server ZIP.
                doc = (ROOT / name).read_text(encoding="utf-8")
                doc = re.sub(r"\]\((?:\.\./)?(?=src/|tests/|tools/)", "](" + online, doc)
                doc = re.sub(r"\]\((?=[\w.-]+\.json\))", "](" + online + "docs/", doc)
                archive.writestr(name, doc)
            elif name.startswith("docs/") and name.endswith((".jpg", ".png", ".svg")):
                archive.write(ROOT / name, name)

    with ZipFile(bundle) as archive:
        if archive.testzip() is not None or archive.read("plugins/" + wheel.name) != wheel.read_bytes():
            raise ValueError("Invalid server ZIP")
    sums = "".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in (wheel, bundle))
    (DIST / "SHA256SUMS.txt").write_text(sums, encoding="utf-8", newline="\n")
    print(sums, end="")


if __name__ == "__main__":
    main()
