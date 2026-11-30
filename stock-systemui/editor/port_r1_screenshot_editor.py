#!/usr/bin/env python3
"""Port the stock R1 screenshot editor to the paired Android 15 framework."""

import argparse
from copy import copy
from hashlib import file_digest
import os
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile


BASE_SHA256 = "4d24fb0253c18ad60b0b6c8abed673466f81bf59eab0cb3899e6ecb2d3c2ae71"
DISPLAY_UTIL = Path("com/smartisan/gallery/tool/b/k.smali")
OLD_DISPLAY_API = "Landroid/app/SmtPCUtils;->isValidExtDisplayId(Landroid/content/Context;)Z"
DISPLAY_API = "Landroid/app/SmartisanDisplayMode;->isValidExtDisplayId(Landroid/content/Context;)Z"
EDITOR_APP = Path("com/android/gallery3d/photoeditor/R1EditorApp.smali")
EDITOR_INIT = """
.method public onCreate()V
    .registers 1

    invoke-super {p0}, Landroid/app/Application;->onCreate()V

    invoke-static {p0}, Lcom/smartisan/gallery/tool/d/b;->Rv(Landroid/app/Application;)V

    return-void
.end method
"""
SIGNATURE = re.compile(r"META-INF/(?:MANIFEST\.MF|[^/]+\.(?:RSA|DSA|EC|SF))", re.I)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    args = parser.parse_args()
    with args.base.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != BASE_SHA256:
            raise ValueError("Screenshot editor input differs from the reviewed APK")

    checkout = Path.cwd()
    work = Path(os.environ["R1_BUILD_SCRATCH"])
    artifacts = Path(os.environ["R1_BUILD_ARTIFACTS"])
    java = checkout / "prebuilts/jdk/jdk21/linux-x86/bin/java"
    smali = checkout / "prebuilts/extract-tools/common/smali"
    zipalign = checkout / "out/host/linux-x86/bin/zipalign"
    java_options = [java, "-XX:ActiveProcessorCount=2", "-Xmx512m", "-jar"]
    modified = {}
    with ZipFile(args.base) as donor:
        for name, source in (("classes.dex", DISPLAY_UTIL), ("classes2.dex", EDITOR_APP)):
            base_dex = work / name
            patched_dex = work / f"android15-{name}"
            tree = work / f"smali-{base_dex.stem}"
            readback = work / f"readback-{base_dex.stem}"
            base_dex.write_bytes(donor.read(name))
            subprocess.run([*java_options, smali / "baksmali.jar", "d", "-a", "35", "-j", "2",
                            base_dex, "-o", tree], check=True)
            path = tree / source
            original = path.read_text()
            if source == DISPLAY_UTIL:
                assert original.count(OLD_DISPLAY_API) == 1
                patched = original.replace(OLD_DISPLAY_API, DISPLAY_API)
            else:
                assert " onCreate()V\n" not in original
                # Reuse the same initialization called by the original Gallery Application.
                patched = original + EDITOR_INIT
            path.write_text(patched)
            subprocess.run([*java_options, smali / "smali.jar", "a", "-a", "35", "-j", "2",
                            tree, "-o", patched_dex], check=True)
            descriptor = f"L{source.with_suffix('').as_posix()};"
            subprocess.run([*java_options, smali / "baksmali.jar", "d", "-a", "35", "-j", "2",
                            "--classes", descriptor, patched_dex, "-o", readback], check=True)
            assert (readback / source).read_text() == patched
            modified[name] = patched_dex.read_bytes()

        raw = work / "editor-unsigned.apk"
        with ZipFile(raw, "x") as package:
            for entry in donor.infolist():
                if SIGNATURE.fullmatch(entry.filename):
                    continue
                data = modified[entry.filename] if entry.filename in modified else donor.read(entry)
                package.writestr(copy(entry), data)
        output = artifacts / "GallerySmartisan-unsigned.apk"
        subprocess.run([zipalign, "-P", "16", "4", raw, output], check=True)
        subprocess.run([zipalign, "-c", "-P", "16", "4", output], check=True)
        with ZipFile(output) as package:
            expected = {name for name in donor.namelist() if not SIGNATURE.fullmatch(name)}
            assert set(package.namelist()) == expected
            assert all(package.read(name) == donor.read(name) for name in expected - modified.keys())

    print(f"Verified the Android 15 display call, original app initialization and APK resources: {output}")


if __name__ == "__main__":
    main()
