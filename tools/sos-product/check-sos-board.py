"""Run Android product and board configuration against the isolated SOS candidate."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys


checkout = Path.cwd()
candidate = Path(sys.argv[1]).resolve()
work = Path(os.environ["R1_BUILD_SCRATCH"]) / "product-config"
work.mkdir()
paths = work / ".module_paths"
paths.mkdir()
filename = "AndroidProducts.mk.list"
source = checkout / "out/.module_paths" / filename
(paths / filename).write_text(source.read_text() + f"\n{candidate / 'AndroidProducts.mk'}\n")
(work / "release-config").symlink_to(checkout / "out/release-config")
(work / "build_date.txt").write_text((checkout / "out/build_date.txt").read_text())

variables = (
    "TARGET_PRODUCT", "TARGET_DEVICE", "TARGET_DEVICE_DIR", "TARGET_BUILD_VARIANT", "TARGET_ARCH",
    "TARGET_BOARD_PLATFORM", "TARGET_OTA_ASSERT_DEVICE", "AB_OTA_UPDATER", "AB_OTA_PARTITIONS",
    "BOARD_BOOTIMAGE_PARTITION_SIZE", "BOARD_DTBOIMG_PARTITION_SIZE", "BOARD_SYSTEMIMAGE_PARTITION_SIZE",
    "BOARD_VENDORIMAGE_PARTITION_SIZE", "PRODUCT_PACKAGES", "PRODUCT_SOONG_NAMESPACES",
    "RELEASE_ACONFIG_VALUE_SETS",
)
environment = dict(os.environ, OUT_DIR=str(work), CALLED_FROM_SETUP="true",
                   TARGET_PRODUCT="sos_trident", TARGET_BUILD_VARIANT="userdebug",
                   TARGET_RELEASE="bp1a", BUILD_DATETIME_FILE=str(work / "build_date.txt"),
                   DUMP_MANY_VARS=" ".join(variables))
command = [checkout / "prebuilts/build-tools/linux-x86/bin/ckati", "-f",
           "build/make/core/config.mk", "dump-many-vars", "MAKECMDGOALS="]
release_key = "PRODUCT_RELEASE_CONFIG_MAPS"
release = subprocess.check_output(command, env=dict(environment, DUMP_MANY_VARS=release_key), text=True)
release_maps = next(line.split("=", 1)[1] for line in release.splitlines()
                    if line.startswith(f"{release_key}="))
environment[release_key] = " ".join(shlex.split(release_maps))
result = subprocess.check_output(command, env=environment, text=True)
values = {}
for line in result.splitlines():
    name, separator, value = line.partition("=")
    if separator and name in variables:
        values[name] = " ".join(shlex.split(value))

assert values["TARGET_PRODUCT"] == "sos_trident"
assert values["TARGET_DEVICE"] == values["TARGET_OTA_ASSERT_DEVICE"] == "trident"
assert values["TARGET_DEVICE_DIR"] == "device/smartisan/trident"
assert values["TARGET_ARCH"] == "arm64" and values["TARGET_BOARD_PLATFORM"] == "sdm845"
assert values["AB_OTA_UPDATER"] == "true"
assert {"boot", "dtbo", "system", "vbmeta", "vendor"} <= set(values["AB_OTA_PARTITIONS"].split())
assert {"R1FoundationSystemUI", "R1FoundationKeyguard", "R2FoundationScreenRecorder",
        "R2FoundationGallery"} <= set(values["PRODUCT_PACKAGES"].split())
assert "//device/smartisan/trident:aconfig_value_set-r1-stock-systemui-bp1a" in (
    values["RELEASE_ACONFIG_VALUE_SETS"].split())

aconfig = checkout / "out/host/linux-x86/bin/aconfig"
declarations = checkout / "frameworks/base"
overrides = checkout / "device/smartisan/trident/stock-systemui/release/aconfig"
flags = (
    ("com.android.server.policy", "r1_use_legacy_global_actions",
     "services/core/java/com/android/server/policy/window_policy_flags.aconfig", "enabled"),
    ("com.android.window.flags", "system_ui_immersive_confirmation_dialog",
     "core/java/android/window/flags/windowing_frontend.aconfig", "disabled"),
)
states = {}
for package, name, declaration, expected in flags:
    cache = work / f"{name}.aconfig.pb"
    subprocess.run([aconfig, "create-cache", "--package", package, "--container", "system",
                    "--declarations", declarations / declaration,
                    "--values", overrides / f"{name}_flag_values.textproto", "--cache", cache], check=True)
    state = subprocess.check_output([aconfig, "dump-cache", "--cache", cache,
                                     "--filter", f"name:{name}", "--format", "{state}"], text=True)
    states[f"{package}.{name}"] = state.strip().lower()
    assert state.strip().lower() == expected, (name, state)
values["R1_ACONFIG_STATES"] = states
values.pop("PRODUCT_PACKAGES")
output = Path(os.environ["R1_BUILD_OUTPUT"])
(output / "sos-board-config.json").write_text(json.dumps(values, indent=2) + "\n")
print("PASS Android product and board config for sos_trident / trident / sdm845")
