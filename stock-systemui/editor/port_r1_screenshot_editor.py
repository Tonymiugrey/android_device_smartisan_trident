#!/usr/bin/env python3
"""Port the stock R1 screenshot editor to the paired Android 15 framework."""

import argparse
from copy import copy
from hashlib import file_digest, sha256
import os
from pathlib import Path
import re
import subprocess
from zipfile import ZIP_STORED, ZipFile


BASE_SHA256 = "4d24fb0253c18ad60b0b6c8abed673466f81bf59eab0cb3899e6ecb2d3c2ae71"
# R1 SOS 7.2.0.3's gallery JNI and its private ARM dependencies.
FACTORY_LIBRARIES = {
    "libjni_beautygallery.so": "f074a862f30461562d66549925fcb52a2f079cfd426dac7be8fd28f39f3315ad",
    "libbeauty_momo_sm.so": "f6381acb91195dfe0337a734a54490a60182157ac1bcc4a9cbb6d4bf7c43cd30",
    "libmmcv_sm.so": "031d7a554d9ec1d9ad6c53f174e78a3b723acea0ef0983255dcdc57dd242c39f",
    "libyuvutils_sm.so": "3c5cacf16489d49c42b4e606bfd1097158563b07a0ba2a26ef2e309378774c49",
    "libvideoprocess.so": "b7f4ef137810f6c7b38e97fbc9b75668747c7432d17922de8bca5f51d5d98df1",
    "libc++.so": "d7fd31eec767c49c231aff7ea4c713d73c6ea2710a7db3b12767a019d11f9e5e",
}
DISPLAY_UTIL = Path("com/smartisan/gallery/tool/b/k.smali")
OLD_DISPLAY_API = "Landroid/app/SmtPCUtils;->isValidExtDisplayId(Landroid/content/Context;)Z"
DISPLAY_API = "Landroid/app/SmartisanDisplayMode;->isValidExtDisplayId(Landroid/content/Context;)Z"
EDITOR_APP = Path("com/android/gallery3d/photoeditor/R1EditorApp.smali")
EDITOR_ACTIVITY = Path("com/android/gallery3d/photoeditor/PhotoEditor3.smali")
EDITOR_CREATE = "    invoke-super {p0, p1}, Lcom/android/gallery3d/photoeditor/PhotoEditor2;->onCreate(Landroid/os/Bundle;)V"
NO_WINDOW_TITLE = """    const/4 v0, 0x1

    invoke-virtual {p0, v0}, Landroid/app/Activity;->requestWindowFeature(I)Z

"""
SCOPED_EDITOR = Path("com/android/gallery3d/photoeditor/R1ScopedEditor.smali")
ORIGINAL_DECODE = "    invoke-static {v0}, Landroid/graphics/BitmapFactory;->decodeStream(Ljava/io/InputStream;)Landroid/graphics/Bitmap;"
MUTABLE_DECODE = """    new-instance v2, Landroid/graphics/BitmapFactory$Options;

    invoke-direct {v2}, Landroid/graphics/BitmapFactory$Options;-><init>()V

    const/4 v3, 0x1

    iput-boolean v3, v2, Landroid/graphics/BitmapFactory$Options;->inMutable:Z

    const/4 v3, 0x0

    invoke-static {v0, v3, v2}, Landroid/graphics/BitmapFactory;->decodeStream(Ljava/io/InputStream;Landroid/graphics/Rect;Landroid/graphics/BitmapFactory$Options;)Landroid/graphics/Bitmap;"""
EDITOR_INIT = """
.method public onConfigurationChanged(Landroid/content/res/Configuration;)V
    .registers 2

    invoke-super {p0, p1}, Landroid/app/Application;->onConfigurationChanged(Landroid/content/res/Configuration;)V

    invoke-static {p0}, Lcom/smartisan/gallery/util/q;->aAp(Landroid/content/Context;)V

    return-void
.end method

.method public onCreate()V
    .registers 1

    invoke-super {p0}, Landroid/app/Application;->onCreate()V

    invoke-static {p0}, Lcom/smartisan/gallery/tool/d/b;->Rv(Landroid/app/Application;)V

    invoke-static {p0}, Lcom/smartisan/gallery/util/q;->initialize(Landroid/content/Context;)V

    return-void
.end method
"""
SIGNATURE = re.compile(r"META-INF/(?:MANIFEST\.MF|[^/]+\.(?:RSA|DSA|EC|SF))", re.I)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("factory_system_lib", type=Path, help="R1 SOS 7.2.0.3 system/lib directory")
    args = parser.parse_args()
    with args.base.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != BASE_SHA256:
            raise ValueError("Screenshot editor input differs from the reviewed APK")
    libraries = {}
    for name, digest in FACTORY_LIBRARIES.items():
        data = (args.factory_system_lib / name).read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Factory editor library differs from the reviewed R1 input: {name}")
        libraries[f"lib/armeabi-v7a/{name}"] = data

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
                # Keep the stock title bar uncovered by Android 15's ActionBar.
                extra, previous, replacement = EDITOR_ACTIVITY, EDITOR_CREATE, NO_WINDOW_TITLE + EDITOR_CREATE
            else:
                assert " onCreate()V\n" not in original and " onConfigurationChanged(" not in original
                # Reuse the same initialization called by the original Gallery Application.
                patched = original + EDITOR_INIT
                # The stock filter stack paints its tiles into the original in place.
                extra, previous, replacement = SCOPED_EDITOR, ORIGINAL_DECODE, MUTABLE_DECODE
            path.write_text(patched)
            extra_path = tree / extra
            extra_source = extra_path.read_text()
            assert extra_source.count(previous) == 1
            extra_path.write_text(extra_source.replace(previous, replacement))
            subprocess.run([*java_options, smali / "smali.jar", "a", "-a", "35", "-j", "2",
                            tree, "-o", patched_dex], check=True)
            descriptor = f"L{source.with_suffix('').as_posix()};"
            subprocess.run([*java_options, smali / "baksmali.jar", "d", "-a", "35", "-j", "2",
                            "--classes", descriptor, patched_dex, "-o", readback], check=True)
            assert (readback / source).read_text() == patched
            extra_descriptor = f"L{extra.with_suffix('').as_posix()};"
            subprocess.run([*java_options, smali / "baksmali.jar", "d", "-a", "35", "-j", "2",
                            "--classes", extra_descriptor, patched_dex, "-o", readback], check=True)
            assert replacement in (readback / extra).read_text()
            modified[name] = patched_dex.read_bytes()

        raw = work / "editor-unsigned.apk"
        with ZipFile(raw, "x") as package:
            for entry in donor.infolist():
                if SIGNATURE.fullmatch(entry.filename):
                    continue
                data = modified[entry.filename] if entry.filename in modified else donor.read(entry)
                package.writestr(copy(entry), data)
            assert not libraries.keys() & set(donor.namelist())
            for name, data in libraries.items():
                package.writestr(name, data, compress_type=ZIP_STORED)
        output = artifacts / "GallerySmartisan-unsigned.apk"
        subprocess.run([zipalign, "-P", "16", "4", raw, output], check=True)
        subprocess.run([zipalign, "-c", "-P", "16", "4", output], check=True)
        with ZipFile(output) as package:
            expected = {name for name in donor.namelist() if not SIGNATURE.fullmatch(name)}
            assert set(package.namelist()) == expected | libraries.keys()
            assert all(package.read(name) == donor.read(name) for name in expected - modified.keys())
            assert all(package.read(name) == data for name, data in libraries.items())

    print(f"Verified the Android 15 display call, original app initialization and APK resources: {output}")


if __name__ == "__main__":
    main()
