#!/usr/bin/env bash
# Offline only. No build tree, package manager, ADB, keys or privileged state modifications.
set -euo pipefail
[[ ${R1_BUILD_RECIPE:-} == offline ]] || { echo 'Use project/scripts/r1-build.py offline' >&2; exit 2; }
umask 077
src=$(cd -- "$(dirname -- "$0")" && pwd)
ROOT=${SMARTISAN_ROOT:-$(cd ../.. && pwd)}
L="$ROOT/sources/lineage-22.2"
B="$L/prebuilts/extract-tools/common/smali"
F="$L/out/soong/.intermediates/frameworks/base/framework/android_common/turbine-combined/framework.jar"
G="$L/out/soong/.intermediates/packages/modules/Permission/framework-s/framework-permission-s.impl/android_common/turbine-combined/framework-permission-s.jar"
[ -s "$F" ] && [ -s "$G" ] || { echo 'Missing target header jars; refusing to use a different SDK.' >&2; exit 1; }
O=${1:?supply a fresh, non-existing offline output directory}; mkdir -- "$O"; cd "$O"
cp "$src"/{FeaturePhoneRoutes.java,AsyncHomeSession.java,AndroidOwnerHomeRoles.java,AtomicHomeJournal.java,AsyncHomeSessionTest.java,OwnerModeBackend.java,AndroidModeAuthority.java,AsyncOwnerHome.java,BackendTest.java,Session.java,OwnedScalarSettings.java,AndroidScalarStore.java,ScalarTest.java,patch-launcher.py,route-tests.py,recover-original.py} .
export SMARTISAN_ROOT="$ROOT"; python3 recover-original.py
unzip -p PowerSavingLauncher-OFFLINE-UNSIGNED.apk classes.dex > original.dex
java -Xmx384m -jar "$B/baksmali.jar" d --api 27 -j 1 -o smali original.dex
python3 patch-launcher.py
mkdir obj helper sysobj
javac --release 8 -cp "$F" -d obj FeaturePhoneRoutes.java
"$L/out/host/linux-x86/bin/d8" --min-api 35 --release --lib "$F" --output helper obj/com/smartisanos/powersaving/launcher/*.class
java -Xmx256m -jar "$B/baksmali.jar" d --api 35 -j 1 -o helper-smali helper/classes.dex
cp helper-smali/com/smartisanos/powersaving/launcher/FeaturePhoneRoutes.smali smali/com/smartisanos/powersaving/launcher/
java -Xmx384m -jar "$B/smali.jar" a --api 35 -j 1 -o updated.dex smali
java -Xmx256m -jar "$B/baksmali.jar" d --api 35 -j 1 --classes 'Lcom/smartisanos/powersaving/launcher/Launcher;,Lcom/smartisanos/powersaving/launcher/FeaturePhoneRoutes;' -o checked updated.dex
python3 "$src/verify-launcher.py"
javac --release 8 -cp "$F:$G" -d sysobj OwnerModeBackend.java AndroidModeAuthority.java AsyncOwnerHome.java BackendTest.java Session.java AtomicHomeJournal.java AsyncHomeSession.java AndroidOwnerHomeRoles.java AsyncHomeSessionTest.java OwnedScalarSettings.java AndroidScalarStore.java ScalarTest.java "$src/recorder-gate/RecorderGate.java" "$src/recorder-gate/DialogOwners.java" "$src/recorder-gate/FeaturePhoneRecordGate.java"
java -ea -cp sysobj AsyncHomeSessionTest | tee async-tests.log
java -ea -cp sysobj ScalarTest | tee scalar-tests.log
java -ea -cp sysobj BackendTest | tee backend-tests.log
python3 route-tests.py | tee routes-tests.log
sha256sum updated.dex *routes-offline-unsigned.apk
