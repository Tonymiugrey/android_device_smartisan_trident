#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

checkout=$(pwd -P)
inputs=$(realpath -e "${1:?staged SOS product artifacts required}")
work=$(realpath -e "$R1_BUILD_SCRATCH")
product=device/smartisan/trident-foundation
board=device/smartisan/trident
target_product=sos_trident
if [[ -f "$inputs/trident-lineage-foundation.patch" ]]; then
    target_product=lineage_trident
fi
package="target/product/trident/obj/PACKAGING/target_files_intermediates/${target_product}-target_files.zip"
prepare_only=
goal=target-files-package
overlay="$work/overlay"
case "${2:-}" in
    "") ;;
    --prepare-only) prepare_only=$2 ;;
    --resume-overlay)
        overlay=$(realpath -e "${3:?previous overlay directory required}")
        runs=$(realpath -e "$checkout/../build-state/trident/runs")
        [[ "$overlay" == "$runs/"*/scratch/overlay ]]
        [[ -f "$overlay/out-upper/soong/build.sos_trident.ninja" ||
           -f "$overlay/out-upper/soong/build.lineage_trident.ninja" ]]
        if [[ "${4:-}" == --framework-res-only ]]; then
            [[ $# == 4 ]]
            goal=framework-res
            package=soong/.intermediates/frameworks/base/core/res/framework-res/android_common/framework-res.apk
        elif [[ "${4:-}" == --framework-services-only ]]; then
            [[ $# == 4 ]]
            goal=framework-services
        else
            [[ $# == 3 ]]
        fi
        ;;
    *) exit 2 ;;
esac
[[ -f "$inputs/$product/AndroidProducts.mk" && -d "$checkout/out/soong" ]]

mkdir -p "$overlay"/{source-base,output-base,source-upper,source-work,out-upper,out-work}
export SOS_CHECKOUT="$checkout" SOS_INPUTS="$inputs" SOS_OVERLAY="$overlay"
export SOS_PREPARE_ONLY="$prepare_only" SOS_TARGET_PACKAGE="$package" SOS_BUILD_GOAL="$goal"
export SOS_TARGET_PRODUCT="$target_product"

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

copy_changed() {
    local source=$1 destination=$2
    if ! cmp -s "$source" "$destination"; then
        mkdir -p "${destination%/*}"
        cp -a -- "$source" "$destination"
    fi
}
product=device/smartisan/trident-foundation
while IFS= read -r -d '' source; do
    copy_changed "$source" "$product/${source#"$inputs/$product/"}"
done < <(find "$inputs/$product" -type f -print0)
apply_patch() {
    local repo=$1 patch=$2
    if ! git -C "$repo" apply --reverse --check "$patch" 2>/dev/null; then
        git -C "$repo" apply "$patch"
    fi
}
if [[ "$SOS_TARGET_PRODUCT" == lineage_trident ]]; then
    unset R1_STOCK_SYSTEMUI R1_ENABLE_DARWIN_SCREEN_RECORDER
    apply_patch device/smartisan/trident "$inputs/trident-lineage-foundation.patch"
else
    apply_patch device/smartisan/trident "$inputs/trident-board-sos.patch"
fi
if [[ -f "$inputs/held-screenshot-device.patch" ]]; then
    apply_patch device/smartisan/trident "$inputs/held-screenshot-device.patch"
fi
for patch in "$inputs/frameworks-base/"*.patch; do
    apply_patch frameworks/base "$patch"
done
apply_patch packages/providers/MediaProvider "$inputs/gallery-recycle-media-provider.patch"
for ids in "$inputs/frameworks-base/"*.txt; do
    copy_changed "$ids" "frameworks/base/core/res/${ids##*/}"
done

set +u
source build/envsetup.sh
lunch "$SOS_TARGET_PRODUCT-bp1a-userdebug"
device=$(get_build_var TARGET_DEVICE)
set -u
[[ "$TARGET_PRODUCT" == "$SOS_TARGET_PRODUCT" && "$device" == trident ]]
if [[ "$SOS_PREPARE_ONLY" == --prepare-only ]]; then
    exit 0
fi
if [[ "$SOS_BUILD_GOAL" == framework-services ]]; then
    platform_modules=(framework-minus-apex services)
    if [[ -f "$inputs/held-screenshot-device.patch" ]]; then
        platform_modules+=(selinux_policy)
    fi
    m -j"$R1_BUILD_SOONG_JOBS" "${platform_modules[@]}"
    exit 0
fi
touch "$R1_BUILD_OUTPUT/target-files-start"
m -j"$R1_BUILD_SOONG_JOBS" "$SOS_BUILD_GOAL"
if [[ "$SOS_BUILD_GOAL" == target-files-package ]]; then
    [[ "out/$SOS_TARGET_PACKAGE" -nt "$R1_BUILD_OUTPUT/target-files-start" ]]
else
    cp "out/$SOS_TARGET_PACKAGE" "$R1_BUILD_ARTIFACTS/framework-res.apk"
fi
BUILD

if [[ "$prepare_only" == --prepare-only || "$goal" != target-files-package ]]; then
    exit 0
fi
source_zip="$overlay/out-upper/$package"
[[ -s "$source_zip" ]]
mv "$source_zip" "$R1_BUILD_ARTIFACTS/${target_product}-target_files.zip"
