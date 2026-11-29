"""Stage the R1 keyguard and the files that its Android 15 service requires."""

import json
import os
from pathlib import Path
from shutil import copyfile
import subprocess
from xml.etree import ElementTree
from zipfile import ZipFile


recipe = Path(__file__).resolve().parent
checkout = Path.cwd()
state = checkout.parent / "build-state/trident"
stock = checkout / "device/smartisan/trident/stock-systemui"
host = checkout / "out/host/linux-x86/bin"
output = Path(os.environ["R1_BUILD_OUTPUT"])
modules = Path(os.environ["R1_BUILD_ARTIFACTS"]) / "r1-keyguard-product"
modules.mkdir()
keyguard = "R1Keyguard.apk"
wallpapers = "R1StockKeyguardWallpapers.apk"
resources = "framework-smartisanos-res.apk"
permissions = "r1-foundation-keyguard-permissions.xml"
overlay = "overlay/frameworks/base/core/res/res/values/config.xml"
candidate = (state / "runs/20261129T054028785516Z-r1-keyguard-statusbar-current-user"
             / "artifacts/R1Keyguard-status-bar-current-user.apk")

for name, source in {
    "Android.bp": recipe / "Android.bp",
    "keyguard.mk": recipe / "keyguard.mk",
    overlay: recipe / overlay,
    permissions: recipe / permissions,
    keyguard: candidate,
    wallpapers: stock / "first-matched" / wallpapers,
    resources: stock / resources,
}.items():
    destination = modules / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    copyfile(source, destination)

subprocess.run([host / "bpfmt", "-o", modules / "Android.bp"],
               check=True, stdout=subprocess.DEVNULL)
subprocess.run([host / "aapt2", "compile", "--dir", (modules / overlay).parents[1],
                "-o", output / "keyguard-overlay.zip"], check=True)


def aapt(*args):
    return subprocess.check_output([host / "aapt2", *args], text=True)


def certificate(apk):
    result = subprocess.check_output([host / "apksigner", "verify", "--min-sdk-version", "28",
                                      "--print-certs", apk], text=True)
    return next(line.split(": ", 1)[1] for line in result.splitlines()
                if line.startswith("Signer #1 certificate SHA-256 digest:"))


manifest = aapt("dump", "xmltree", "--file", "AndroidManifest.xml", modules / keyguard)
assert 'sharedUserId(0x0101000b)="android.uid.system"' in manifest
component = ElementTree.parse(modules / overlay).find("string[@name='config_keyguardComponent']").text
assert component == "com.smartisanos.keyguard/com.smartisanos.keyguard.KeyguardService"
service = manifest.split(f'="{component.split("/")[1]}"', 1)[1].split("E: ", 1)[0]
assert 'permission(0x01010006)="android.permission.CONTROL_KEYGUARD"' in service
assert "exported(0x01010010)=true" in service
assert "directBootAware(0x01010505)=true" in service
assert "package: name='com.smartisanos.wallpapers'" in aapt("dump", "badging", modules / wallpapers)

allowlist_key = "privapp-permissions[@package='com.smartisanos.keyguard']"
previous_permissions = ElementTree.parse(stock / "r1-stock-ui-permissions.xml").find(allowlist_key)
allowlist = ElementTree.parse(modules / permissions).getroot()
assert len(allowlist) == 1
grants = [node.attrib["name"] for node in allowlist.find(allowlist_key)]
assert grants == [node.attrib["name"] for node in previous_permissions]
assert all(f'="{permission}"' in manifest for permission in grants)

resource_table = aapt("dump", "resources", modules / resources)
assert "Package name=smartisanos id=02" in resource_table
assert "resource 0x02040006 color/emg_shadow PUBLIC" in resource_table
for name in (keyguard, wallpapers, resources):
    with ZipFile(modules / name) as archive:
        assert archive.testzip() is None, name

platform_reference = checkout / "out/target/product/trident/system/framework/framework-res.apk"
signer = certificate(modules / keyguard)
assert signer == certificate(platform_reference)

report = {
    "keyguard_service": component,
    "keyguard_signer_sha256": signer,
    "keyguard_allowlist": grants,
    "install_paths": {
        keyguard: "/system_ext/priv-app/R1FoundationKeyguard/R1FoundationKeyguard.apk",
        wallpapers: ("/system_ext/app/R1FoundationKeyguardWallpapers/"
                     "R1FoundationKeyguardWallpapers.apk"),
        permissions: f"/system_ext/etc/permissions/{permissions}",
        resources: f"/system/etc/smartisan-ui/{resources}",
    },
}
(output / "keyguard-product-inputs.json").write_text(json.dumps(report, indent=2) + "\n")
print("PASS Keyguard service, package permissions, platform signature, separate R1 resources and overlay")
