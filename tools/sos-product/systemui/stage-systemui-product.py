"""Stage the original R1 SystemUI and verify its Android 15 resource contract."""

from hashlib import file_digest
import json
import os
from pathlib import Path
import re
from shutil import copyfile
import subprocess
from xml.etree import ElementTree


recipe = Path(__file__).resolve().parent
checkout = Path.cwd()
state = checkout.parent / "build-state/trident"
base = checkout / "frameworks/base"
host = checkout / "out/host/linux-x86/bin"
stock = checkout / "device/smartisan/trident/stock-systemui"
target = checkout / "out/target/product/trident/system"
output = Path(os.environ["R1_BUILD_OUTPUT"])
artifacts = Path(os.environ["R1_BUILD_ARTIFACTS"])
modules = artifacts / "r1-systemui-product"
modules.mkdir()

name = "R1FirstMatchedSystemUI.apk"
candidate = state / "runs/20261128T214353220226Z-r1-screenshot-tile-listener-signed/artifacts" / name
permissions = "r1-foundation-systemui-permissions.xml"
overlay = "overlay/frameworks/base/core/res/res/values/config.xml"
for filename in ("Android.bp", "systemui.mk", permissions, overlay):
    destination = modules / filename
    destination.parent.mkdir(parents=True, exist_ok=True)
    copyfile(recipe / filename, destination)
apk = modules / name
copyfile(candidate, apk)

subprocess.run([host / "bpfmt", "-o", modules / "Android.bp"],
               check=True, stdout=subprocess.DEVNULL)
subprocess.run([host / "aapt2", "compile", "--dir", (modules / overlay).parents[1],
                "-o", output / "systemui-overlay.zip"], check=True)
subprocess.run([host / "zipalign", "-c", "-P", "16", "4", apk], check=True)


def aapt(*args):
    return subprocess.check_output([host / "aapt2", *args], text=True)


def certificate(path):
    result = subprocess.check_output([host / "apksigner", "verify", "--min-sdk-version", "28",
                                      "--print-certs", path], text=True)
    return next(line.split(": ", 1)[1] for line in result.splitlines()
                if line.startswith("Signer #1 certificate SHA-256 digest:"))


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


device_selection = (state / "runs/20261129-r1-consolidated-platform-list"
                    / "output/target-selection.log").read_text()
assert f"{digest(apk)} SYSTEM/system_ext/priv-app/R1FirstMatchedSmartisanSystemUI/{name}" in device_selection
reference = target / "framework/framework-res.apk"
assert f"{digest(reference)} SYSTEM/framework/framework-res.apk" in device_selection
assert certificate(apk) == certificate(reference)

badging = aapt("dump", "badging", apk)
assert "package: name='com.android.systemui'" in badging
assert "targetSdkVersion:'35'" in badging
assert "uses-library-not-required:'org.apache.http.legacy'" in badging
manifest = aapt("dump", "xmltree", "--file", "AndroidManifest.xml", apk)
assert '="SystemUIService"' in manifest
assert '="com.android.systemui.mediaprojection.permission.MediaProjectionPermissionActivity"' in manifest
assert '=".ImageWallpaper"' in manifest
wallpaper = ElementTree.parse(modules / overlay).find("string[@name='image_wallpaper_component']").text
assert wallpaper == "com.android.systemui/com.android.systemui.ImageWallpaper"
allowlist_key = "privapp-permissions[@package='com.android.systemui']"
old = ElementTree.parse(stock / "r1-stock-ui-permissions.xml").find(allowlist_key)
new = ElementTree.parse(modules / permissions).getroot()
assert len(new) == 1
assert [node.attrib for node in old] == [node.attrib for node in new.find(allowlist_key)]

ids = "r1-74ea-power-stable-ids-f30398f9c695.txt"
copyfile(base / "core/res" / ids, artifacts / ids)
expected = dict(re.findall(r"^android:(\S+) = (0x[0-9a-f]+)",
                           (artifacts / ids).read_text(), re.MULTILINE))
actual = {name: value for value, name in re.findall(
    r"^    resource (0x[0-9a-f]+) (\S+)", aapt("dump", "resources", reference), re.MULTILINE)}
assert expected, "empty stable resource ID input"
differences = [name for name, value in expected.items() if actual.get(name) != value]
assert not differences, f"framework-res ID mismatches: {differences[:20]}"

patch = artifacts / "r1-framework-resource-id-flag.patch"
copyfile(recipe / patch.name, patch)
source = "core/res/Android.bp"
baseline = Path(os.environ["R1_BUILD_SCRATCH"]) / "frameworks-base"
(baseline / source).parent.mkdir(parents=True)
(baseline / source).write_bytes(subprocess.check_output(["git", "-C", base, "show", f"HEAD:{source}"]))
subprocess.run(["git", "apply", "--check", patch], cwd=baseline, check=True)

report = {
    "package": "com.android.systemui",
    "apk_sha256": digest(apk),
    "reference_framework_res_sha256": digest(reference),
    "framework_res_matching_ids": len(expected),
    "framework_res_stable_ids_path": f"frameworks/base/core/res/{ids}",
    "framework_res_blueprint_patch": patch.name,
    "install_path": "/system_ext/priv-app/R1FoundationSystemUI/R1FoundationSystemUI.apk",
    "wallpaper_component": wallpaper,
}
(output / "systemui-product-inputs.json").write_text(json.dumps(report, indent=2) + "\n")
print(f"PASS SystemUI release candidate, platform signer and {len(expected)} reference framework resource IDs")
