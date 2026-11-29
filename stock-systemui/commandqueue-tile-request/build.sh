#!/usr/bin/env bash
set -euo pipefail
umask 077
src=$(cd -- "$(dirname -- "$0")" && pwd)
device_checkout=$(git -C "$src" rev-parse --show-toplevel)
export SMARTISAN_ROOT=${SMARTISAN_ROOT:-$(cd "$device_checkout/../../../../.." && pwd)}
root=$SMARTISAN_ROOT; L="$root/sources/lineage-22.2"
B="$L/prebuilts/extract-tools/common/smali"
head="$root/tmp/r1-8734-overlimit-offline.04jIF5AY"; apk="$(cat "$head/work.path")/proof/SystemUI-UNSIGNED-review.apk"
echo "8734d8c7b9bca5f0f2655c14cb26edde44ac1b0274df2a0bdefc63012673afaa  $apk" |sha256sum -c
dest=${1:?fresh working directory}; mkdir "$dest"; cd "$dest"
unzip -p "$apk" classes.dex > canonical.dex
java -Xmx448m -jar "$B/baksmali.jar" d -j 1 -a 35 -o source canonical.dex
python3 "$src/patch.py" source
java -Xmx640m -jar "$B/smali.jar" a -j 1 -a 35 -o classes.dex source
java -Xmx256m -jar "$B/baksmali.jar" d -j 1 -a 35 --classes 'Lcom/android/systemui/statusbar/CommandQueue;,Lcom/android/systemui/statusbar/CommandQueue$H;,Lcom/android/systemui/statusbar/CommandQueue$Callbacks;,Lcom/android/systemui/statusbar/phone/PhoneStatusBar;,Lcom/android/systemui/qs/external/TileServices;,Lcom/android/systemui/statusbar/phone/QSTileHost;' -o readback classes.dex
python3 "$src/readback.py" "$apk"
Z="$L/out/host/linux-x86/bin/zipalign"; "$Z" -P 16 4 unaligned.apk SystemUI-tile-request-REVIEW-ONLY.apk; "$Z" -c -P 16 4 SystemUI-tile-request-REVIEW-ONLY.apk
sha256sum classes.dex SystemUI-tile-request-REVIEW-ONLY.apk
