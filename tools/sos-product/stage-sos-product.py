"""Assemble and import the independent R1 product using the existing Android build parser."""

import argparse
from difflib import unified_diff
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
from shutil import copyfile
import subprocess
from xml.etree import ElementTree
from zipfile import ZipFile


recipe = Path(__file__).resolve().parent
checkout = Path.cwd()
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("release_inputs", type=Path, help="directory of pinned APK and JAR inputs")
parser.add_argument("--lineage", action="store_true", help="inherit the complete LOS phone product")
parser.add_argument("--held-screenshot", action="store_true",
                    help="stage the matched R1 screenshot menu and enable its held-key entry")
args = parser.parse_args()
release_inputs = args.release_inputs
artifacts = Path(os.environ["R1_BUILD_ARTIFACTS"])
output = Path(os.environ["R1_BUILD_OUTPUT"])
product = artifacts / "device/smartisan/trident-foundation"
product.parent.mkdir(parents=True)

prebuilts = json.loads((recipe / "release-inputs.json").read_text())
for name, expected in prebuilts.items():
    with (release_inputs / name).open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Release input differs from its reviewed digest: {name}")
    destination = product / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    copyfile(release_inputs / name, destination)

configs = (
    "Android.bp", "AndroidProducts.mk", "sos_trident.mk", "r1-board-sos.mk",
    "gallery.mk", "smartisanos.folder.xml",
    "keyguard/Android.bp", "keyguard/keyguard.mk", "keyguard/r1-foundation-keyguard-permissions.xml",
    "keyguard/overlay/frameworks/base/core/res/res/values/config.xml",
    "recorder/Android.bp", "recorder/recorder.mk",
    "recorder/r2-foundation-recorder-default-permissions.xml",
    "systemui/Android.bp", "systemui/systemui.mk", "systemui/r1-foundation-systemui-permissions.xml",
    "systemui/overlay/frameworks/base/core/res/res/values/config.xml",
)
if args.lineage:
    configs = (*configs, "lineage-foundation.mk")
for name in configs:
    destination = product / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    copyfile(recipe / name, destination)

if args.held_screenshot:
    with ZipFile(product / "systemui/R1FirstMatchedSystemUI.apk") as apk:
        required = {b"Lcom/android/systemui/screenshot/r1port/SosHeldScroll;",
                    b"R1HeldScreenshotMenu"}
        for name in apk.namelist():
            if re.fullmatch(r"classes\d*\.dex", name):
                dex = apk.read(name)
                required = {marker for marker in required if marker not in dex}
        assert not required, ("R1 screenshot activation requires the matched SystemUI", required)
    with (product / "systemui/systemui.mk").open("a") as config:
        config.write("\nPRODUCT_PRODUCT_PROPERTIES += ro.sos.r1_screenshot_chord=true\n")
    policy = (recipe.parent.parent / "stock-systemui/first-matched/tools/held-screenshot"
              / "activation-policy.patch")
    subprocess.run(["git", "apply", "--check", "--whitespace=error", policy],
                   cwd=recipe.parent.parent, check=True)
    copyfile(policy, artifacts / "held-screenshot-device.patch")

reference = "device/smartisan/trident/device.mk"
hardware = (checkout / reference).read_text()
test_modules = ("SmartisanUiRuntimeProbe", "SmartisanUiComposeDemo", "SmartisanUiCatalog")
assert all(hardware.count(name) == 1 for name in test_modules)
hardware = re.sub(r"(?m)^    SmartisanUiRuntime \\\n    SmartisanUiRuntimeProbe \\\n"
                  r"    SmartisanUiComposeDemo \\\n    SmartisanUiCatalog$",
                  "    SmartisanUiRuntime", hardware, count=1)
assert all(name not in hardware for name in test_modules)
(product / "r1_hardware.mk").write_text("LOCAL_PATH := device/smartisan/trident\n" + hardware)

board = "device/smartisan/trident/BoardConfig.mk"
board_reference = (checkout / board).read_text()
board_with_sos = board_reference + "\ninclude device/smartisan/trident-foundation/r1-board-sos.mk\n"
(artifacts / "trident-board-sos.patch").write_text("".join(unified_diff(
    board_reference.splitlines(keepends=True), board_with_sos.splitlines(keepends=True),
    "a/BoardConfig.mk", "b/BoardConfig.mk")))

lineage_graph = []
if args.lineage:
    path = "device/smartisan/trident/lineage_trident.mk"
    original = (checkout / path).read_text()
    anchor = "# Device identifier. This must come after all inclusions."
    assert original.count(anchor) == 1
    include = "device/smartisan/trident-foundation/lineage-foundation.mk"
    modified = original.replace(anchor, f"$(call inherit-product,{include})\n\n{anchor}")
    (artifacts / "trident-lineage-foundation.patch").write_text("".join(unified_diff(
        original.splitlines(keepends=True), modified.splitlines(keepends=True),
        "a/lineage_trident.mk", "b/lineage_trident.mk")))
    graph_entry = output / "lineage-product-graph-input.mk"
    graph_entry.write_text(modified.replace(include, str(product / "lineage-foundation.mk")))
    lineage_graph = [f"LINEAGE_PRODUCT_FILE={graph_entry}", "R1_STOCK_SYSTEMUI=false",
                     "R1_ENABLE_DARWIN_SCREEN_RECORDER=false"]

patches = artifacts / "frameworks-base"
patches.mkdir()
base = checkout / "frameworks/base"
gallery_patches = recipe.parent.parent / "stock-systemui/first-matched/r2-gallery/patches"
for source in (recipe / "tnt-platform-context.patch",
               recipe / "gallery-text-size.patch",
               gallery_patches / "gallery-resolver-resources.patch",
               gallery_patches / "gallery-resolver-choices.patch",
               gallery_patches / "gallery-resolver-history.patch",
               gallery_patches / "gallery-resolver-user-cleanup.patch",
               gallery_patches / "gallery-resolver-recommendations.patch",
               gallery_patches / "gallery-resolver-badge.patch",
               gallery_patches / "gallery-resolver-keyguard-launch.patch",
               recipe / "recorder/recorder-overlay-appop.patch",
               recipe / "recorder/recorder-screencast.patch",
               recipe / "recorder/recorder-show-touches.patch",
               recipe / "systemui/r1-framework-resource-id-flag.patch",
               base / "core/res/r1-74ea-power-stable-ids-f30398f9c695.txt"):
    copyfile(source, patches / source.name)

if args.held_screenshot:
    owner = base / "services/core/java/com/android/server/policy/patches/r1-held-screenshot"
    copyfile(owner / "framework.patch", patches / "held-screenshot-framework.patch")
    copyfile(owner / "services.patch", patches / "held-screenshot-services.patch")
    copyfile(owner / "held-preview-lease.patch", patches / "held-screenshot-preview-lease.patch")

baseline = Path(os.environ["R1_BUILD_SCRATCH"]) / "frameworks-base"
baseline.mkdir()
patch_series = sorted(patches.glob("*.patch"))
for patch in patch_series:
    for name in re.findall(r"^--- a/(.+)$", patch.read_text(), re.MULTILINE):
        path = baseline / name
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(subprocess.check_output(["git", "-C", base, "show", f"HEAD:{name}"]))
subprocess.run(["git", "apply", "--check", *patch_series], cwd=baseline, check=True)

media_provider_patch = gallery_patches / "gallery-recycle-media-provider.patch"
subprocess.run(["git", "apply", "--check", media_provider_patch],
               cwd=checkout / "packages/providers/MediaProvider", check=True)
copyfile(media_provider_patch, artifacts / media_provider_patch.name)

kati = checkout / "prebuilts/build-tools/linux-x86/bin/ckati"
graph = subprocess.check_output([kati, "-f", recipe / "check-sos-product.mk",
                                 f"CANDIDATE={product}", *lineage_graph, "check"], text=True)
(output / "sos-product-graph.txt").write_text(graph)
values = dict(line.split("=", 1) for line in graph.splitlines()
              if line.startswith(("name=", "device=", "packages=", "overlays=",
                                  "rro_excluded_overlays=", "pin_resource_ids=")))
expected_product = "lineage_trident" if args.lineage else "sos_trident"
assert values["name"] == expected_product and values["device"] == "trident"
assert values["pin_resource_ids"] == "true"
packages = set(values["packages"].split())
selected = ("R1FoundationSystemUI", "R1FoundationKeyguard", "R2FoundationScreenRecorder",
            "R2FoundationGallery", "GallerySmartisan", "SmartisanAmapLocation",
            "SmartisanWeatherRevived", "SmartisanUiRuntime", "LineageSettingsProvider")
assert set(selected) <= packages
excluded_probes = () if args.lineage else test_modules
assert packages.isdisjoint((*excluded_probes, "R1FirstMatchedSmartisanSystemUI",
                            "R1FirstMatchedKeyguardSmartisan", "R2SmartisanLocalGallery",
                            "smartisanos.folder.xml", "SmartisanR2FolderFramework"))
overlays = set(values["overlays"].split())
if args.lineage:
    assert "vendor/lineage/overlay/common" in overlays
assert {str(product / "systemui/overlay"), str(product / "keyguard/overlay")} <= overlays
transition = Path("device/smartisan/trident/stock-systemui/first-matched/transition-overlay")
assert str(transition) in overlays
assert str(transition) in values["rro_excluded_overlays"].split()
transition_config = (checkout / transition
                     / "frameworks/base/core/res/res/values/r1_sos_task_animation_opt_in.xml")
assert ElementTree.parse(transition_config).find(
    "bool[@name='config_r1SosDefaultTaskAnimation']").text == "true"
with ZipFile(product / "systemui/R1FirstMatchedSystemUI.apk") as apk:
    transition_dex_sha256 = sha256(apk.read("classes8.dex")).hexdigest()
assert transition_dex_sha256 == "5cbc07f197734a779f0e43b31bfb0cfead463ebba03df7f197095e0cfee2e75b"

report = {
    "product": values["name"],
    "device": values["device"],
    "selected_modules": list(selected),
    "total_explicit_packages": len(packages),
    "hardware_product_input": reference,
    "board_config": board,
    "product_integration_patch": ("trident-lineage-foundation.patch" if args.lineage
                                  else "trident-board-sos.patch"),
    "product_install_path": "device/smartisan/trident-foundation",
    "frameworks_base_inputs": sorted(path.name for path in patches.iterdir()),
    "media_provider_input": media_provider_patch.name,
    "held_screenshot": args.held_screenshot,
    "release_prebuilts_sha256": prebuilts,
    "task_transition": {
        "overlay": str(transition),
        "config_r1SosDefaultTaskAnimation": True,
        "systemui_classes8_sha256": transition_dex_sha256,
    },
}
(output / "sos-product-inputs.json").write_text(json.dumps(report, indent=2) + "\n")
print(f"PASS {values['name']} Android product inheritance, {len(packages)} packages,"
      f" framework patch series checks ({len(patch_series)} patches)")
