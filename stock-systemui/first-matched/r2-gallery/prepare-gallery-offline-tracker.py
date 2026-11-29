"""Separate Gallery's existing offline tracker from the original shared R2 ABI."""

import os
from copy import copy
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile


sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from port_r2_gallery import canonical_smali_digest
from port_shortcuts_location import JAVA, SIGNATURE, SMALI, digest, disassemble


source = Path(sys.argv[1])
if digest(source) != "3d5cfd1619169a6e294016accb868d64f08b2f8252fcff798578596a9a93a6fa":
    raise ValueError(f"Unexpected resource-enabled Gallery input: {source}")

legacy = "smartisanos/app/tracker/Agent"
private = "org/opensmartisanos/gallery/r2/OfflineTracker"
legacy_descriptor = f"L{legacy};"
private_descriptor = f"L{private};"
legacy_file = Path(legacy + ".smali")
private_file = Path(private + ".smali")
work = Path(os.environ["R1_BUILD_SCRATCH"])
replacements = {}
definition_count = 0


def rewrite_dex(dex_name, contents):
    global definition_count
    directory = work / Path(dex_name).stem
    directory.mkdir()
    source_dex = directory / "input.dex"
    source_dex.write_bytes(contents)
    tree = directory / "source"
    disassemble(source_dex, tree)
    changed = 0
    for path in tree.rglob("*.smali"):
        code = path.read_text()
        if legacy.replace("/", ".") in code:
            raise ValueError(f"Unexpected reflective name of {legacy} in {path}")
        if legacy_descriptor not in code:
            continue
        path.write_text(code.replace(legacy_descriptor, private_descriptor))
        changed += 1
        if path.relative_to(tree) == legacy_file:
            definition_count += 1
            relocated = tree / private_file
            relocated.parent.mkdir(parents=True, exist_ok=True)
            path.rename(relocated)
    if not changed:
        return None

    desired = {path.relative_to(tree): canonical_smali_digest(path)
               for path in tree.rglob("*.smali")}
    assembled = directory / "updated.dex"
    subprocess.run([JAVA, "-Xmx800m", "-jar", SMALI / "smali.jar", "a", "-a", "35",
                    "-j", "3", tree, "-o", assembled], check=True)
    readback = directory / "readback"
    disassemble(assembled, readback)
    actual = {path.relative_to(readback): canonical_smali_digest(path)
              for path in readback.rglob("*.smali")}
    if actual != desired:
        raise ValueError(f"Unexpected DEX changes in {dex_name}")
    print(f"{dex_name}: renamed tracker references in {changed} classes", flush=True)
    return assembled.read_bytes()


with ZipFile(source) as original:
    for member in original.namelist():
        if re.fullmatch(r"classes(?:\d+)?\.dex", member):
            updated = rewrite_dex(member, original.read(member))
            if updated is not None:
                replacements[member] = updated
    assert definition_count == 1 and replacements

    output = Path(os.environ["R1_BUILD_ARTIFACTS"]) / source.name
    retained = [entry for entry in original.infolist() if not SIGNATURE.fullmatch(entry.filename)]
    with ZipFile(output, "x") as candidate:
        for entry in retained:
            data = replacements.get(entry.filename)
            candidate.writestr(copy(entry), original.read(entry) if data is None else data)
    with ZipFile(output) as candidate:
        assert candidate.namelist() == [entry.filename for entry in retained]
        assert all(candidate.read(name) == original.read(name)
                   for name in candidate.namelist() if name not in replacements)
print(digest(output), output)
