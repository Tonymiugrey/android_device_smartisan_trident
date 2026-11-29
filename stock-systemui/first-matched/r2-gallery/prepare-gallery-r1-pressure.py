"""Adapt only the original R2 detector's pressure classification to R1."""

from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile


sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from port_r2_gallery import canonical_smali_digest
from port_shortcuts_location import JAVA, digest, disassemble, edit, prepare, replace_once


source = Path(sys.argv[1])
reference_apk = "79e95b826e18851bd73f0fecda822313ab25e2d79521c33ff17d22f66d0ab2d4"
reference_contents = "932ffa8d499a1f79ce6ec3a1af597a87670394f4c6fa1950384ac2110dc109b6"
scratch = Path(os.environ["R1_BUILD_SCRATCH"])
output = Path(os.environ["R1_BUILD_OUTPUT"])
artifacts = Path(os.environ["R1_BUILD_ARTIFACTS"])


def contents_digest(apk_path):
    # Parallel assembly can reorder DEX data while retaining identical classes.
    work = scratch / "verify-input"
    work.mkdir()
    contents = sha256()
    with ZipFile(apk_path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError(f"Duplicate ZIP entries: {apk_path}")
        for name in sorted(names):
            contents.update(name.encode() + b"\0")
            data = archive.read(name)
            if not re.fullmatch(r"classes(?:\d+)?\.dex", name):
                contents.update(sha256(data).digest())
                continue
            dex_file = work / name
            dex_file.write_bytes(data)
            tree = dex_file.with_suffix("")
            disassemble(dex_file, tree)
            for path in sorted(tree.rglob("*.smali")):
                contents.update(path.relative_to(tree).as_posix().encode() + b"\0")
                contents.update(bytes.fromhex(canonical_smali_digest(path)))
    return contents.hexdigest()


source_digest = digest(source)
if source_digest != reference_apk and contents_digest(source) != reference_contents:
    raise ValueError(f"Unexpected offline-tracker Gallery input: {source}")

classes = scratch / "java"
dex = scratch / "dex"
classes.mkdir()
dex.mkdir()

helper = "org/opensmartisanos/gallery/r2/R1GalleryPressure"
sdk = Path("prebuilts/sdk/35/public/android.jar")
java = Path(__file__).with_name("R1GalleryPressure.java")
subprocess.run([JAVA.with_name("javac"), "--release", "11", "-cp", sdk, "-d", classes, java],
               check=True)
subprocess.run(["out/host/linux-x86/bin/d8", "--lib", sdk, "--min-api", "30", "--output", dex,
                classes / (helper + ".class")], check=True)

detector = "com/smartisan/gallery/ui/ForceTouchDetector"
owner = f"L{detector};"
view_smt = "Lsmartisanos/api/ViewSmt;"


def patch(tree):
    disassemble(dex / "classes.dex", tree)
    path = tree / (detector + ".smali")
    path.write_text(replace_once(
        path.read_text(), f".field public mViewSmt:{view_smt}\n\n", ""))
    initialization = f"""    .line 4
    invoke-static {{}}, {view_smt}->getInstance(){view_smt}

    move-result-object p1

    iput-object p1, p0, {owner}->mViewSmt:{view_smt}

"""
    edit(path, "<init>(Lcom/smartisan/gallery/app/GalleryActivity;"
         "Lcom/smartisan/gallery/ui/GLView$OnTouchListener;)V",
         lambda method: replace_once(method, initialization, ""))

    access = f"    iget-object v0, p0, {owner}->mViewSmt:{view_smt}\n\n"
    old = (f"    invoke-virtual {{v0, v1, v3}}, {view_smt}"
           "->isForceTouch(Landroid/content/Context;F)Z")
    new = f"    invoke-static {{v1, v3}}, L{helper};->isPressed(Landroid/content/Context;F)Z"

    def adapt(method):
        assert method.count(access) == method.count(old) == 2
        return method.replace(access, "").replace(old, new)

    edit(path, "onTouch(Landroid/view/MotionEvent;)Z", adapt)
    assert view_smt not in path.read_text()


prepare(source, source_digest, patch, {detector + ".smali"}, artifacts, output,
        added={helper + ".smali"}, dex_entry="classes2.dex",
        smali_digest=canonical_smali_digest)
