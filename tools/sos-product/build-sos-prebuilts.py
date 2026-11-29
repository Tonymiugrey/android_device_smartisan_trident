"""Run and verify the SOS prebuilt installation targets on the isolated Soong graph."""

import argparse
import json
import os
from pathlib import Path
from socket import gethostname
import subprocess
from time import time
from xml.etree import ElementTree
from zipfile import ZipFile


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("source", type=Path)
parser.add_argument("--dry-run", action="store_true")
parser.add_argument("--apks-only", action="store_true",
                    help="sign Gallery and stage the raw framework JAR without boot-image preopt")
args = parser.parse_args()

checkout = Path.cwd()
source = args.source.resolve()
output = Path(os.environ["R1_BUILD_OUTPUT"])
host = checkout / "out/host/linux-x86/bin"
# soong_ui normally creates these before invoking Ninja.
for filename, value in {"build_number.txt": str(int(time())), "build_hostname.txt": gethostname()}.items():
    metadata = source / "out/soong" / filename
    if not metadata.exists():
        metadata.write_text(value + "\n")
graph = output / "combined-sos.ninja"
graph.write_text("builddir = out\npool highmem_pool\n depth = 4\n"
                 "subninja out/soong/build.sos_trident.ninja\n")
apps = {
    "R1FoundationSystemUI": ("system_ext/priv-app", "R1FoundationSystemUI.apk", "com.android.systemui"),
    "R1FoundationKeyguard": ("system_ext/priv-app", "R1FoundationKeyguard.apk", "com.smartisanos.keyguard"),
    "R1FoundationKeyguardWallpapers": ("system_ext/app", "R1FoundationKeyguardWallpapers.apk",
                                      "com.smartisanos.wallpapers"),
    "R2FoundationGallery": ("product/app", "R2FoundationGallery.apk", "com.android.gallery3d"),
    "R2FoundationScreenRecorder": ("system_ext/app", "R1DarwinScreenRecorder.apk",
                                  "com.smartisanos.screenrecorder"),
}
inputs = {
    "R1SmartisanFrameworkResources": "etc/smartisan-ui/framework-smartisanos-res.apk",
    "r2-foundation-resource-path": "etc/smartisan-ui/r2-framework-smartisanos-res.apk",
    "r2-foundation-shared-library": "system_ext/etc/permissions/r2-foundation-smartisanos.folder.xml",
    "r1-foundation-keyguard-permissions": "system_ext/etc/permissions/r1-foundation-keyguard-permissions.xml",
    "r1-foundation-systemui-permissions": "system_ext/etc/permissions/r1-foundation-systemui-permissions.xml",
    "r2-foundation-recorder-default-permissions":
        "system_ext/etc/default-permissions/r2-foundation-recorder-default-permissions.xml",
    "SmartisanR2FoundationFramework": "system_ext/framework/SmartisanR2FoundationFramework.jar",
}
goals = [f"{name}-install" for name in (*apps, *inputs) if name != "R1SmartisanFrameworkResources"]
goals.append("device.smartisan.trident-R1SmartisanFrameworkResources-install")
soong = source / "out/soong"
system = soong / "target/product/trident/system"
gallery_signed = ("out/soong/.intermediates/device/smartisan/trident-foundation/"
                  "R2FoundationGallery/android_common/signed/R2FoundationGallery.apk")
if args.apks_only:
    goals.remove("R2FoundationGallery-install")
    goals.remove("SmartisanR2FoundationFramework-install")
    goals += [gallery_signed, str((system / inputs["SmartisanR2FoundationFramework"]).relative_to(source))]
command = [checkout / "prebuilts/build-tools/linux-x86/bin/ninja", "-f", graph,
           "-j", os.environ["R1_BUILD_MAIN_JOBS"]]
if args.dry_run:
    command.append("-n")
subprocess.run([*command, *goals], check=True, cwd=source)
if args.dry_run:
    raise SystemExit(0)

install_paths = {}
for module, (directory, filename, package) in apps.items():
    apk = system / directory / module / filename
    if args.apks_only and module == "R2FoundationGallery":
        apk = source / gallery_signed
    badging = subprocess.check_output([host / "aapt2", "dump", "badging", apk], text=True)
    assert f"package: name='{package}'" in badging
    if module == "R2FoundationScreenRecorder":
        assert "uses-permission: name='android.permission.POST_NOTIFICATIONS'" in badging
    subprocess.run([host / "apksigner", "verify", "--min-sdk-version", "28", apk], check=True)
    with ZipFile(apk) as archive:
        assert archive.testzip() is None, apk
    install_paths[module] = str(apk)

for module, relative in inputs.items():
    path = system / relative
    assert path.stat().st_size > 0
    install_paths[module] = str(path)

library = ElementTree.parse(install_paths["r2-foundation-shared-library"]).find("library")
assert library.attrib == {"name": "smartisanos.folder",
                          "file": "/system_ext/framework/SmartisanR2FoundationFramework.jar"}
legacy_library = system / "system_ext/etc/permissions/smartisanos.folder.xml"
assert not legacy_library.exists()
recorder_defaults = ElementTree.parse(
    install_paths["r2-foundation-recorder-default-permissions"]
).find("exception[@package='com.smartisanos.screenrecorder']/permission")
assert recorder_defaults is not None and recorder_defaults.attrib == {
    "name": "android.permission.POST_NOTIFICATIONS", "fixed": "false",
}
(output / "sos-prebuilt-install-paths.json").write_text(json.dumps({
    "boot_image_preopt_requested": not args.apks_only,
    "artifacts": install_paths,
}, indent=2) + "\n")
print("PASS Soong application APKs, resource files and package permission declarations")
