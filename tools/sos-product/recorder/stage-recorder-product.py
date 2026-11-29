"""Stage the original handset recorder and its Android 15 overlay AppOp adapter."""

import json
import os
from pathlib import Path
from shutil import copyfile
import subprocess
from zipfile import ZipFile


recipe = Path(__file__).resolve().parent
checkout = Path.cwd()
state = checkout.parent / "build-state/trident"
host = checkout / "out/host/linux-x86/bin"
output = Path(os.environ["R1_BUILD_OUTPUT"])
artifacts = Path(os.environ["R1_BUILD_ARTIFACTS"])
modules = artifacts / "r2-recorder-product"
modules.mkdir()

name = "R1DarwinScreenRecorder.apk"
candidate = (state / "runs/20261128T220906207577Z-r1-recorder-consent-identity-signed"
             / "artifacts" / name)
copyfile(candidate, modules / name)
for filename in ("Android.bp", "recorder.mk", "r2-foundation-recorder-default-permissions.xml"):
    copyfile(recipe / filename, modules / filename)

base = checkout / "frameworks/base"
patch = artifacts / "recorder-overlay-appop.patch"
copyfile(recipe / patch.name, patch)
service = "services/core/java/com/android/server/policy/PermissionPolicyService.java"
baseline = Path(os.environ["R1_BUILD_SCRATCH"]) / "frameworks-base"
source = baseline / service
source.parent.mkdir(parents=True)
source.write_bytes(subprocess.check_output(["git", "-C", base, "show", f"HEAD:{service}"]))
subprocess.run(["git", "apply", "--check", patch], cwd=baseline, check=True)

subprocess.run([host / "bpfmt", "-o", modules / "Android.bp"],
               check=True, stdout=subprocess.DEVNULL)
apk = modules / name
manifest = subprocess.check_output([host / "aapt2", "dump", "badging", apk], text=True)
assert "package: name='com.smartisanos.screenrecorder'" in manifest
assert "uses-permission: name='android.permission.SYSTEM_ALERT_WINDOW'" in manifest
assert "uses-permission: name='android.permission.FOREGROUND_SERVICE_MEDIA_PROJECTION'" in manifest
assert "android.permission.CAPTURE_VIDEO_OUTPUT" not in manifest
subprocess.run([host / "apksigner", "verify", "--min-sdk-version", "28", apk], check=True)
subprocess.run([host / "zipalign", "-c", "-P", "16", "4", apk], check=True)

with ZipFile(apk) as archive:
    assert archive.testzip() is None
    assert all(b"R1RecorderTrace" not in archive.read(dex) for dex in archive.namelist()
               if dex.startswith("classes") and dex.endswith(".dex"))

report = {
    "package": "com.smartisanos.screenrecorder",
    "install_path": f"/system_ext/app/R2FoundationScreenRecorder/{name}",
    "permission_patch": patch.name,
    "patch_repository": "frameworks/base",
}
(output / "recorder-product-inputs.json").write_text(json.dumps(report, indent=2) + "\n")
print("PASS recorder Blueprint, manifest, signature, 16 KiB alignment and overlay policy patch")
