#!/usr/bin/env bash
set -euo pipefail
[[ ${R1_BUILD_RECIPE:-} == offline ]] || { echo 'Use project/scripts/r1-build.py offline' >&2; exit 2; }
umask 077
src=$(cd -- "$(dirname -- "$0")" && pwd); root=${SMARTISAN_ROOT:-$(cd ../.. && pwd)}; L="$root/sources/lineage-22.2"
B="$L/prebuilts/extract-tools/common/smali"; F="$L/out/soong/.intermediates/frameworks/base/framework/android_common/turbine-combined/framework.jar"
apk=$(realpath "${2:?original SystemUI APK required}")
echo "8734d8c7b9bca5f0f2655c14cb26edde44ac1b0274df2a0bdefc63012673afaa  $apk" |sha256sum -c
dest=${1:?fresh working directory};mkdir "$dest";cd "$dest";mkdir obj dex test
javac --release 8 -d test "$src/RecorderGate.java" "$src/DialogOwners.java" "$src/RecordGateTest.java"; java -ea -cp test com.smartisanos.r1.featurephone.RecordGateTest
javac --release 8 -cp "$F" -d obj "$src/RecorderGate.java" "$src/DialogOwners.java" "$src/FeaturePhoneRecordGate.java"
"$L/out/host/linux-x86/bin/d8" --min-api 35 --release --lib "$F" --output dex obj/com/smartisanos/r1/featurephone/*.class
unzip -p "$apk" classes.dex > canonical.dex
java -Xmx512m -jar "$B/baksmali.jar" d -j 1 -a 35 -o source canonical.dex
python3 "$src/insert.py" source
java -Xmx256m -jar "$B/baksmali.jar" d -j 1 -a 35 -o source dex/classes.dex
java -Xmx640m -jar "$B/smali.jar" a -j 1 -a 35 -o classes.dex source
java -Xmx256m -jar "$B/baksmali.jar" d -j 1 -a 35 --classes 'Lcom/android/systemui/qs/tiles/PowerSaveTile;,Lcom/android/systemui/qs/tiles/PowerSaveTile$2;,Lcom/android/systemui/qs/tiles/PowerSaveTile$4;,Lcom/android/systemui/global/dialogs/PowerSaveDialog;,Lcom/android/systemui/statusbar/policy/PowerSaveController;,Lcom/smartisanos/r1/featurephone/FeaturePhoneRecordGate;,Lcom/smartisanos/r1/featurephone/FeaturePhoneRecordGate$1;' -o readback classes.dex
python3 "$src/verify.py" "$apk"
Z="$L/out/host/linux-x86/bin/zipalign"; "$Z" -P 16 4 unaligned.apk SystemUI-record-gate-REVIEW-ONLY.apk; "$Z" -c -P 16 4 SystemUI-record-gate-REVIEW-ONLY.apk
sha256sum classes.dex SystemUI-record-gate-REVIEW-ONLY.apk
