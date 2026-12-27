"""Package the two NetEase packs with their license texts and source notice."""
# SPDX-License-Identifier: LGPL-3.0-only
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
BP, RP = ROOT / "behavior_pack", ROOT / "resource_pack"
NOTICES = ("LICENSE", "NOTICE.md", "licenses/COPYING", "licenses/Create-Octo-Arms-MIT.txt")


def main():
    bp, rp = (json.loads((p / "manifest.json").read_text("utf-8")) for p in (BP, RP))
    version = bp["header"]["version"]
    dependency = {"uuid": rp["header"]["uuid"], "version": version}
    if version != rp["header"]["version"] or dependency not in bp["dependencies"]:
        raise ValueError("Check the BP and RP versions and the resource pack dependency")
    target = ROOT / "dist" / ("HorsingAround_NetEase_v%s-PE.zip" % ".".join(map(str, version)))
    target.parent.mkdir(exist_ok=True)
    with ZipFile(target, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        # NetEase expects this directory even when all entities are vanilla.
        archive.writestr("behavior_pack/entities/", b"")
        for pack in (BP, RP):
            for path in sorted(pack.rglob("*")):
                if path.is_file() and path.suffix in {".py", ".json", ".png"}:
                    archive.write(path, path.relative_to(ROOT).as_posix())
        for name in NOTICES:
            archive.write(ROOT / name, "behavior_pack/" + name)
    print(target)


if __name__ == "__main__":
    main()
