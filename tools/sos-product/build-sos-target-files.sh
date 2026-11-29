#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

checkout=$(pwd -P)
inputs=$(realpath -e "${1:?staged SOS product artifacts required}")
work=$(realpath -e "$R1_BUILD_SCRATCH")
product=device/smartisan/trident-foundation
board=device/smartisan/trident
package=target/product/trident/obj/PACKAGING/target_files_intermediates/sos_trident-target_files.zip
prepare_only=
overlay="$work/overlay"
case "${2:-}" in
    "") ;;
    --prepare-only) prepare_only=$2 ;;
    --resume-overlay)
        overlay=$(realpath -e "${3:?previous overlay directory required}")
        runs=$(realpath -e "$checkout/../build-state/trident/runs")
        [[ "$overlay" == "$runs/"*/scratch/overlay ]]
        [[ -f "$overlay/out-upper/soong/build.sos_trident.ninja" ]]
        ;;
    *) exit 2 ;;
esac
[[ -f "$inputs/$product/AndroidProducts.mk" && -d "$checkout/out/soong" ]]

mkdir -p "$overlay"/{source-base,output-base,source-upper,source-work,out-upper,out-work}
export SOS_CHECKOUT="$checkout" SOS_INPUTS="$inputs" SOS_OVERLAY="$overlay"
export SOS_PREPARE_ONLY="$prepare_only" SOS_TARGET_PACKAGE="$package"

unshare --user --map-root-user --mount --propagation private bash -euo pipefail <<'BUILD'
tree="$SOS_CHECKOUT"
overlay="$SOS_OVERLAY"
inputs="$SOS_INPUTS"
mount --bind "$tree" "$overlay/source-base"
mount -o remount,bind,ro "$overlay/source-base"
mount --bind "$tree/out" "$overlay/output-base"
mount -o remount,bind,ro "$overlay/output-base"
mount -t overlay overlay -o "userxattr,lowerdir=$overlay/source-base,upperdir=$overlay/source-upper,workdir=$overlay/source-work" "$tree"
mount -t overlay overlay -o "userxattr,lowerdir=$overlay/output-base,upperdir=$overlay/out-upper,workdir=$overlay/out-work" "$tree/out"
cd "$tree"
[[ $(stat -f -c %T .) == overlayfs && $(stat -f -c %T out) == overlayfs ]]

cp -a "$inputs/device/smartisan/trident-foundation" device/smartisan/
apply_patch() {
    local repo=$1 patch=$2
    if ! git -C "$repo" apply --reverse --check "$patch" 2>/dev/null; then
        git -C "$repo" apply "$patch"
    fi
}
apply_patch device/smartisan/trident "$inputs/trident-board-sos.patch"
for patch in "$inputs/frameworks-base/"*.patch; do
    apply_patch frameworks/base "$patch"
done
cp "$inputs/frameworks-base/"*.txt frameworks/base/core/res/
if [[ -n "${SOS_SOONG_BOOTSTRAP_MEMORY_LIMIT:-}" ]]; then
    apply_patch build/soong \
        "$tree/device/smartisan/trident/tools/sos-product/soong-bootstrap-memory.patch"
fi

set +u
source build/envsetup.sh
lunch sos_trident-bp1a-userdebug
device=$(get_build_var TARGET_DEVICE)
set -u
[[ "$TARGET_PRODUCT" == sos_trident && "$device" == trident ]]
if [[ "$SOS_PREPARE_ONLY" == --prepare-only ]]; then
    exit 0
fi
touch "$R1_BUILD_OUTPUT/target-files-start"
m -j"$R1_BUILD_SOONG_JOBS" target-files-package
[[ "out/$SOS_TARGET_PACKAGE" -nt "$R1_BUILD_OUTPUT/target-files-start" ]]
BUILD

if [[ "$prepare_only" == --prepare-only ]]; then
    exit 0
fi
source_zip="$overlay/out-upper/$package"
[[ -s "$source_zip" ]]
mv "$source_zip" "$R1_BUILD_ARTIFACTS/sos_trident-target_files.zip"
