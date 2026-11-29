"""Stage the reviewed R2 gallery and its Android 15 platform inputs."""

from hashlib import file_digest
import json
import os
from pathlib import Path
from shutil import copyfile
import subprocess
from xml.etree import ElementTree
from zipfile import ZipFile


recipe = Path(__file__).resolve().parent
checkout = Path.cwd()
runs = checkout.parent / "build-state/trident/runs"
refs = checkout.parent / "references/roms/darwin-8.5.3/filesystem/system/system/framework"
output = Path(os.environ["R1_BUILD_ARTIFACTS"])
modules = output / "r2-gallery-product"
modules.mkdir()

paths = {
    "Android.bp": recipe / "Android.bp",
    "gallery.mk": recipe / "gallery.mk",
    "smartisanos.folder.xml": recipe / "smartisanos.folder.xml",
    "R2GallerySmartisan.apk": (
        runs / "20261129T042918216634Z-r2-gallery-r1-pressure/artifacts/R2GallerySmartisan.apk"),
    "smartisanos.jar": (
        runs / "20261129T044910838440Z-r2-gallery-stock-display-mode/output/smartisanos.jar"),
    "r2-framework-smartisanos-res.apk": (
        refs / "framework-smartisanos-res/framework-smartisanos-res.apk"),
}
platform_patch = recipe / "tnt-platform-context.patch"
subprocess.run(["git", "-C", checkout / "frameworks/base", "apply", "--check", platform_patch],
               check=True)

for name, source in paths.items():
    copyfile(source, modules / name)
copyfile(platform_patch, output / platform_patch.name)

host = checkout / "out/host/linux-x86/bin"
subprocess.run([host / "bpfmt", "-o", modules / "Android.bp"],
               check=True, stdout=subprocess.DEVNULL)
badging = subprocess.check_output([host / "aapt2", "dump", "badging",
                                   modules / "R2GallerySmartisan.apk"], text=True)
library = ElementTree.parse(modules / "smartisanos.folder.xml").getroot().find("library")
assert "package: name='com.android.gallery3d'" in badging
assert f"uses-library:'{library.attrib['name']}'" in badging
assert library.attrib["file"] == "/system_ext/framework/SmartisanR2FoundationFramework.jar"

with ZipFile(modules / "smartisanos.jar") as framework:
    assert framework.getinfo("classes.dex").file_size
    assert framework.testzip() is None
with ZipFile(modules / "r2-framework-smartisanos-res.apk") as resources:
    assert resources.getinfo("resources.arsc").file_size
    assert resources.testzip() is None

destinations = {
    "R2GallerySmartisan.apk": "/product/app/R2FoundationGallery/R2FoundationGallery.apk",
    "smartisanos.jar": library.attrib["file"],
    "smartisanos.folder.xml": "/system_ext/etc/permissions/r2-foundation-smartisanos.folder.xml",
    "r2-framework-smartisanos-res.apk": "/system/etc/smartisan-ui/r2-framework-smartisanos-res.apk",
}
proof = {}
for name in paths:
    with (modules / name).open("rb") as stream:
        proof[name] = {"sha256": file_digest(stream, "sha256").hexdigest()}
    if name in destinations:
        proof[name]["install_path"] = destinations[name]
with (output / platform_patch.name).open("rb") as stream:
    proof[platform_patch.name] = {"sha256": file_digest(stream, "sha256").hexdigest(),
                                  "repository": "frameworks/base"}
report = Path(os.environ["R1_BUILD_OUTPUT"]) / "gallery-product-inputs.json"
report.write_text(json.dumps(proof, indent=2) + "\n")
print("PASS blueprint syntax, required Gallery library, input APK/JAR integrity and platform patch")
