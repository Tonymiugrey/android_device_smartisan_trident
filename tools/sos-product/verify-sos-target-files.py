"""Verify the reviewed R2 migration inputs in the SOS target-files archive."""

import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
from struct import unpack_from
import subprocess
import tempfile
from xml.etree import ElementTree
from zipfile import ZipFile


def read_package(outer, installed, source, core_only=False, asset_prefix=None,
                 verify_payload=False):
    with ZipFile(BytesIO(outer.read(installed))) as built, ZipFile(source) as reviewed:
        if core_only:
            relevant = re.compile(r"(?:classes\d*\.dex|AndroidManifest\.xml|resources\.arsc)")
            payload = ("res/", "assets/", "lib/") if verify_payload else ()
            if asset_prefix is not None:
                payload += (asset_prefix,)

            def entries(package):
                return {entry.filename for entry in package.infolist()
                        if relevant.fullmatch(entry.filename)
                        or (not entry.is_dir() and entry.filename.startswith(payload))}

            names = entries(reviewed)
            assert names == entries(built), installed
            if asset_prefix:
                assert any(name.startswith(asset_prefix) for name in names), (source, asset_prefix)
        else:
            names = set(reviewed.namelist())
            assert set(built.namelist()) == names, installed
        assert names, installed
        for name in names:
            assert built.read(name) == reviewed.read(name), (installed, name)


def dex_defines(dex, descriptor):
    def uint(offset):
        return unpack_from("<I", dex, offset)[0]

    strings, types, classes = uint(60), uint(68), uint(100)
    for index in range(uint(96)):
        type_index = uint(classes + 32 * index)
        string_index = uint(types + 4 * type_index)
        start = uint(strings + 4 * string_index)
        while dex[start] & 0x80:
            start += 1
        start += 1
        if dex[start:dex.index(b"\x00", start)] == descriptor:
            return True
    return False


def check_dex_classes(outer, member, descriptors):
    with ZipFile(BytesIO(outer.read(member))) as jar:
        dexes = [jar.read(name) for name in jar.namelist() if re.fullmatch(r"classes\d*\.dex", name)]
        assert dexes, member
        for descriptor in descriptors:
            assert any(dex_defines(dex, descriptor) for dex in dexes), (member, descriptor)


def check_dex_methods(outer, checks, scratch):
    checkout = Path(__file__).resolve().parents[5]
    java = checkout / "prebuilts/jdk/jdk21/linux-x86/bin/java"
    baksmali = checkout / "prebuilts/extract-tools/common/smali/baksmali.jar"
    with tempfile.TemporaryDirectory(prefix="dex-readback-", dir=scratch) as folder:
        work = Path(folder)
        dex_path = work / "readback.dex"
        for member, class_name, method, markers in checks:
            descriptor = f"L{class_name};"
            with ZipFile(BytesIO(outer.read(member))) as package:
                dexes = (package.read(name) for name in package.namelist()
                         if re.fullmatch(r"classes\d*\.dex", name))
                matches = [dex for dex in dexes if dex_defines(dex, descriptor.encode())]
                assert len(matches) == 1, (member, descriptor)
                dex_path.write_bytes(matches[0])
            subprocess.run([java, "-jar", baksmali, "d", "-a", "35", "-j", "2",
                            "--classes", descriptor, "-o", work, dex_path], check=True)
            source = work / f"{class_name}.smali"
            body = re.search(r"(?ms)^\.method (?:[^\n]* )?" + re.escape(method)
                             + r"\n(.*?)^\.end method$", source.read_text())
            assert body is not None, (member, method)
            for marker in markers:
                assert marker in body[1], (member, method, marker)


def check_screencast(outer, recorder, framework, services, scratch):
    manager = "android/media/projection/MediaProjectionManager"
    binder = "com/android/server/media/projection/MediaProjectionManagerService$BinderService"
    projection = "com/smartisanos/screenrecorder/a15/DarwinPhoneProjection"
    floating = "com/smartisanos/screenrecorder/extscreen/ExtFloatingViewManager"
    overlay = "com/smartisanos/screenrecorder/a15/DarwinPhoneWindow"
    permissions = "com/smartisanos/screenrecorder/permission/PermissionsActivity"
    check_dex_methods(outer, (
        (recorder, projection, "request(Landroid/app/Activity;)Landroid/content/Intent;",
         ("key_touch_assistant_status", f"L{manager};->createSmartisanRecorderResult")),
        (recorder, "com/smartisanos/screenrecorder/a15/DarwinConsentActivity", "onPostResume()V",
         ("requestMissingAudioPermission", "DarwinCountdown;->enqueue")),
        (recorder, permissions, "onCreate(Landroid/os/Bundle;)V",
         ("android.permission.RECORD_AUDIO", "0x20d4", "Activity;->requestPermissions")),
        (recorder, permissions, "onRequestPermissionsResult(I[Ljava/lang/String;[I)V",
         ("0x20d4", "->checkSelfPermission", "r1_audio_request_blocked", "->sendResult")),
        (recorder, floating, "r2MountOriginalPhone()Landroid/view/View;",
         ("ExtPaintWindow;->addWindowView", "->phoneStockAccepted", "->mExtPaintWindow")),
        (recorder, floating, "brushButtonClicked(ZI)V",
         ("->mIsRecording", "ExtPaintWindow;->show", "ExtPaintWindow;->hide")),
        (recorder, floating, "uiTurnToIdleInternal()V",
         ("ExtPaintWindow;->hide", "->brushBtnSetChecked")),
        (recorder, floating, "cameraButtonClicked(Z)V", ("R1FrontCamera;->toggle",)),
        (recorder, floating, "r1SetOriginalFront(Z)V",
         ("->phoneStockAccepted", "DarwinFrontAttachment;->showAfterAttach")),
        (recorder, floating, "showAttachedFront(Landroid/view/View;)V",
         ("->stockCameraRootAllowed", "->openCamera")),
        (recorder, overlay, "lambda$changed$0$com-smartisanos-screenrecorder-a15-DarwinPhoneWindow()V",
         ("->allows()Z", "->close()V")),
        (recorder, "com/smartisanos/screenrecorder/a15/DarwinR2SavedNotice",
         "post(Landroid/content/Context;Landroid/net/Uri;)V",
         ("->setDataAndType", "com.android.gallery3d.app.Gallery", "const v8, 0x4000000",
          "->setPendingIntentCreatorBackgroundActivityStartMode", "PendingIntent;->getActivity")),
        (framework, manager, "createSmartisanRecorderResult(Landroid/app/Activity;Z)Landroid/content/Intent;",
         ("IMediaProjectionManager;->createSmartisanRecorderProjection",)),
        (services, binder,
         "createSmartisanRecorderProjection(Landroid/os/IBinder;Z)Landroid/media/projection/IMediaProjection;",
         ("Binder;->getCallingUid", "ApplicationInfo;->isSystemApp", "ApplicationInfo;->isSystemExt",
          "DevicePolicyCache;->isScreenCaptureAllowed", "getTopVisibleActivities",
          "limitToSmartisanRecorder")),
        (services, "com/android/server/media/projection/MediaProjectionManagerService$MediaProjection",
         "notifyVirtualDisplayCreated(I)V", ("mSmartisanRecorderShowTouches",)),
    ), scratch)


def resource_ids(aapt2, apk):
    resources = subprocess.check_output([aapt2, "dump", "resources", apk], text=True)
    return {name: resource_id for resource_id, name in re.findall(
        r"^    resource (0x[0-9a-f]+) (\S+)", resources, re.MULTILINE)}


def check_resolver_resources(outer, member, scratch, resolver_framework):
    aapt2 = Path(__file__).resolve().parents[5] / "out/host/linux-x86/bin/aapt2"
    with tempfile.TemporaryDirectory(prefix="resolver-resources-", dir=scratch) as folder:
        apk = Path(folder) / "framework-res.apk"
        with outer.open(member) as source, apk.open("wb") as destination:
            shutil.copyfileobj(source, destination)
        actual = resource_ids(aapt2, apk)
    required = {
        "style/Theme.SosGalleryResolver",
        "style/Theme.SosGalleryResolverPanel",
        "array/r2_gallery_resolver_social_apps",
        "drawable/r2_gallery_resolver_clone_badge",
        "string/r2_gallery_resolver_choose_activity",
        "string/r2_gallery_resolver_no_applications",
        "string/r2_gallery_resolver_which_application",
        "string/r2_gallery_resolver_which_home_application",
    }
    assert required <= actual.keys(), (member, sorted(required - actual.keys()))
    if resolver_framework:
        expected = resource_ids(aapt2, resolver_framework)
        assert required <= expected.keys(), resolver_framework
        changed = sorted(name for name, resource_id in expected.items()
                         if actual.get(name) != resource_id)
        assert not changed, (member, "Resource IDs differ from resolver build", changed[:20])


def check_recorder_audio(outer, member, scratch):
    check_dex_classes(outer, member, (
        b"Lcom/smartisanos/screenrecorder/a15/DarwinAudioRecording;",
        b"Lcom/smartisanos/screenrecorder/phone/ui/ScreenRecorderSettings;",
    ))
    aapt2 = Path(__file__).resolve().parents[5] / "out/host/linux-x86/bin/aapt2"
    with tempfile.TemporaryDirectory(prefix="recorder-audio-", dir=scratch) as folder:
        apk = Path(folder) / "recorder.apk"
        with outer.open(member) as source, apk.open("wb") as destination:
            shutil.copyfileobj(source, destination)
        manifest = subprocess.check_output(
            [aapt2, "dump", "xmltree", "--file", "AndroidManifest.xml", apk], text=True)
    for name in ("RECORD_AUDIO", "FOREGROUND_SERVICE_MICROPHONE"):
        assert f'"android.permission.{name}"' in manifest, name
    for name in ("ScreenRecorderSettings", "OptionsActivity", "CountDownActivity",
                 "ActivityPermissionActivity"):
        assert re.search(r'android:name\([^)]*\)="[^"]*\.' + name + r'"', manifest), name
    assert re.search(r"foregroundServiceType\([^)]*\)=0x0*a0\b", manifest, re.I), member
    assert '"smartisanos.folder"' in manifest, member


def check_lineage_power_overlay(outer, member, scratch):
    aapt2 = Path(__file__).resolve().parents[5] / "out/host/linux-x86/bin/aapt2"
    with tempfile.TemporaryDirectory(prefix="power-overlay-", dir=scratch) as folder:
        apk = Path(folder) / "framework-res-product-overlay.apk"
        apk.write_bytes(outer.read(member))
        resources = subprocess.check_output([aapt2, "dump", "resources", apk], text=True)
    for name, value in (
        ("bool/config_supportLongPressPowerWhenNonInteractive", "true"),
        ("integer/config_longPressOnPowerBehavior", "1"),
    ):
        assert re.search(rf"(?m)^    resource 0x[0-9a-f]+ {name}\n +\(\) {value}$",
                         resources), (member, name, value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target_files", type=Path)
    parser.add_argument("release_inputs", type=Path)
    parser.add_argument("--product", choices=("sos_trident", "lineage_trident"),
                        default="sos_trident")
    parser.add_argument("--resolver-framework", type=Path,
                        help="framework-res.apk used to assemble the resolver JAR")
    parser.add_argument("--require-recorder-audio", action="store_true",
                        help="require the stock recorder settings and audio implementation")
    parser.add_argument("--require-screencast", action="store_true",
                        help="require the paired system recorder APK and ScreenCast framework")
    parser.add_argument("--require-held-screenshot", action="store_true",
                        help="require the matched R1 screenshot APK, framework and product switch")
    args = parser.parse_args()
    with ZipFile(args.target_files) as package:
        names = set(package.namelist())
        properties = package.read("SYSTEM/build.prop").decode().splitlines()
        assert {f"ro.build.flavor={args.product}-userdebug", "ro.build.product=trident",
                "ro.build.version.sdk=35"} <= set(properties)
        partitions = set(package.read("META/ab_partitions.txt").decode().splitlines())
        assert {"boot", "vbmeta", "system", "vendor"} <= partitions
        assert not any(name.endswith("/SmartisanR2FolderFramework.jar") for name in names)
        assert not any(name.endswith("/R2SmartisanLocalGallery.apk") for name in names)

        def installed(*choices):
            matches = [name for name in choices if name in names]
            assert len(matches) == 1, matches or choices
            return matches[0]

        ext = ("SYSTEM/system_ext", "SYSTEM_EXT")
        product = ("SYSTEM/product", "PRODUCT")
        installed(*(f"{p}/priv-app/LineageSettingsProvider/LineageSettingsProvider.apk"
                    for p in ext))
        installed(*(f"{p}/etc/permissions/privapp_whitelist_org.lineageos.lineagesettings.xml"
                    for p in ext))
        gallery = installed(*(f"{p}/app/R2FoundationGallery/R2FoundationGallery.apk"
                              for p in product))
        editor = installed(*(f"{p}/app/R1FoundationScreenshotEditor/GallerySmartisan.apk"
                              for p in ext))
        assert all(f"{p}/app/GallerySmartisan/GallerySmartisan.apk" not in names for p in ext)
        systemui = installed(*(f"{p}/priv-app/R1FoundationSystemUI/R1FoundationSystemUI.apk"
                               for p in ext))
        keyguard = installed(*(f"{p}/priv-app/R1FoundationKeyguard/R1FoundationKeyguard.apk"
                               for p in ext))
        wallpapers = installed(*(f"{p}/app/R1FoundationKeyguardWallpapers/R1FoundationKeyguardWallpapers.apk"
                                 for p in ext))
        recorder = installed(*(f"{p}/app/R2FoundationScreenRecorder/R1DarwinScreenRecorder.apk"
                                for p in ext))
        library = installed(*(f"{p}/framework/SmartisanR2FoundationFramework.jar" for p in ext))
        resources = "SYSTEM/etc/smartisan-ui/r2-framework-smartisanos-res.apk"
        for name, source, core_only in (
            (gallery, "R2GallerySmartisan.apk", True),
            (editor, "screenshot-editor/GallerySmartisan.apk", True),
            (systemui, "systemui/R1FirstMatchedSystemUI.apk", True),
            (keyguard, "keyguard/R1Keyguard.apk", True),
            (wallpapers, "keyguard/R1StockKeyguardWallpapers.apk", True),
            (recorder, "recorder/R1DarwinScreenRecorder.apk", True),
            (library, "smartisanos.jar", False),
            (resources, "r2-framework-smartisanos-res.apk", False),
        ):
            read_package(package, name, args.release_inputs / source, core_only,
                         asset_prefix="assets/stock_filters/" if name == gallery else None,
                         verify_payload=name in (gallery, editor, recorder, systemui))
        check_dex_classes(package, gallery, (b"Lcom/android/gallery3d/photoeditor/StockPhotoEditorShare;",))
        check_dex_classes(package, library, (
            b"Lsmartisanos/api/VibratorSmt;",
            b"Lsmartisanos/api/ViewSmt;",
            b"Lsmartisanos/api/IntentSmt;",
            b"Lsmartisanos/api/StockIntentExtras;",
            b"Lsmartisanos/view/animation/TweenInterpolator;",
            b"Lsmartisanos/api/TextViewSmt;",
            b"Lsmartisanos/app/ResolverDialog;",
            b"Lsmartisanos/app/RevoneResolverDialog;",
            b"Lsmartisanos/app/StockResolverProfiles;",
            b"Lsmartisanos/util/ResolverCloneBadge;",
        ))
        framework = "SYSTEM/framework/framework.jar"
        services = "SYSTEM/framework/services.jar"
        framework_res = "SYSTEM/framework/framework-res.apk"
        check_dex_classes(package, framework, (
            b"Landroid/app/SmartisanDisplayMode;",
            b"Landroid/app/SmartisanResolverHistory;",
            b"Landroid/app/SmartisanResolverRecommendations;",
        ))
        check_dex_classes(package, services, (b"Lcom/android/server/pm/SmartisanShareRecommendations;",))
        scratch = os.environ.get("R1_BUILD_SCRATCH", args.target_files.parent)
        check_resolver_resources(package, framework_res, scratch, args.resolver_framework)
        verified = [gallery, editor, systemui, keyguard, wallpapers, recorder, library, resources,
                    framework, services, framework_res]
        if args.product == "lineage_trident":
            overlay = installed(*(f"{p}/overlay/framework-res__lineage_trident__auto_generated_rro_product.apk"
                                  for p in product))
            check_lineage_power_overlay(package, overlay, scratch)
            verified.append(overlay)
        if args.require_recorder_audio:
            check_recorder_audio(package, recorder, scratch)
        if args.require_screencast:
            check_screencast(package, recorder, framework, services, scratch)
        if args.require_held_screenshot:
            check_dex_classes(package, systemui, (
                b"Lcom/android/systemui/screenshot/R1CropSurface;",
                b"Lcom/android/systemui/screenshot/r1port/SosHeldScroll;",
            ))
            check_dex_classes(package, framework, (b"Lcom/android/internal/util/R1ScreenshotOwnerProof;",))
            check_dex_classes(package, services, (b"Lcom/android/server/policy/R1ScreenshotChord;",))
            check_dex_methods(package, (
                (services, "com/android/server/wm/R1WindowLeaseFactory$Lease", "isValid()Z",
                 ("isHeldPreview", "->mCurrentFocus", "->revokeLocked")),
                (systemui, "com/android/systemui/screenshot/GlobalScreenshot",
                 "<init>(Landroid/content/Context;Z)V", ("const/16 v5, 0x7f4",)),
                (systemui, "com/android/systemui/qs/tiles/ScreenshotTile$2", "run()V",
                 ("0x13e", "->sendEvent(IIIJJZ)V")),
                (editor, "com/android/gallery3d/photoeditor/PhotoEditor3",
                 "onCreate(Landroid/os/Bundle;)V", ("Activity;->requestWindowFeature",)),
                (editor, "com/android/gallery3d/photoeditor/R1ScopedEditor",
                 "load()V", ("BitmapFactory$Options;->inMutable",)),
                (systemui, "com/android/systemui/screenshot/r1standard/R1ShortSavedVisual",
                 "open(Landroid/graphics/Bitmap;)Z", ("0x7f4", "->createWindowContext", "->setType")),
                (systemui, "com/android/systemui/screenshot/r1standard/R1LegacySavedPreview$Slot",
                 "open()Z", ("0x7f4", "->createWindowContext", "->setType", "->addFlags", "->chrome:")),
                (systemui, "com/android/systemui/screenshot/r1standard/R1LegacySavedPreview",
                 "configure(Landroid/view/Window;Ljava/lang/String;)V",
                 ("0x7d8", "->setType", "Window;->getAttributes",
                  "LayoutParams;->setTitle(Ljava/lang/CharSequence;)V")),
                (systemui, "com/android/systemui/screenshot/r1standard/R1LongCapture",
                 "probe(Landroid/content/Context;IILjava/util/function/BooleanSupplier;)Lcom/android/systemui/screenshot/r1standard/R1LongCapture;",
                 ("0x7d8", "->createWindowContext")),
                (systemui, "com/android/systemui/statusbar/r1toast/OriginalArtwork",
                 "apply(Landroid/content/Context;Landroid/view/View;)V",
                 ("->getPadding", "->getVisibility", "->setPadding", "->setTextSize", "->setGravity")),
                (systemui, "com/android/systemui/statusbar/notification/NotificationInflater",
                 "isR1CoreTextRemoteView(Landroid/widget/RemoteViews;Landroid/service/notification/StatusBarNotification;)Z",
                 ("->getLayoutId", "->contentView", "->getNotificationStyle")),
                (systemui, "com/android/systemui/statusbar/notification/NotificationInflater$AsyncInflationTask",
                 "doInBackground([Ljava/lang/Void;)Lcom/android/systemui/statusbar/notification/NotificationInflater$InflationProgress;",
                 ("com.smartisanos.screenrecorder", "screenrecorder_channel_id", "->getChannelId")),
                (systemui, "com/android/systemui/statusbar/notification/NotificationHeaderViewWrapper",
                 "resolveHeaderViews()V", ("->updateIconColorFilter",)),
                (systemui, "com/android/systemui/util/NotificationUtil",
                 "setIconColorFilter(Landroid/view/View;ILandroid/graphics/PorterDuff$Mode;Z)V",
                 ("->isWhiteDrawable", "smartisan_notification_icon_bg", "->setBackgroundResource",
                  "->setPadding", "->clearColorFilter")),
                (systemui, "com/android/systemui/util/BitmapUtil",
                 "isWhiteDrawable(Landroid/graphics/drawable/Drawable;)Z",
                 ("->HARDWARE", "->ARGB_8888", "Bitmap;->copy", "->r1MeasureWhiteDrawable",
                  "IllegalArgumentException")),
            ), scratch)
            with ZipFile(BytesIO(package.read(framework_res))) as resources_apk:
                assert "res/drawable/smartisan_notification_icon_bg.xml" in resources_apk.namelist()
            product_prop = installed(*(f"{p}/etc/build.prop" for p in product))
            property_contexts = installed(*(f"{p}/etc/selinux/product_property_contexts"
                                            for p in product))
            assert "ro.sos.r1_screenshot_chord=true" in package.read(product_prop).decode().splitlines()
            assert re.search(r"(?m)^ro\.sos\.r1_screenshot_chord\s+"
                             r"u:object_r:r1_screenshot_chord_prop:s0\s+exact\s+bool$",
                             package.read(property_contexts).decode()), property_contexts
        library_xml = installed(*(f"{p}/etc/permissions/r2-foundation-smartisanos.folder.xml"
                                  for p in ext))
        defaults = installed(*(f"{p}/etc/default-permissions/r2-foundation-recorder-default-permissions.xml"
                                for p in ext))
        assert ElementTree.fromstring(package.read(library_xml)).find("library").attrib == {
            "name": "smartisanos.folder",
            "file": "/system_ext/framework/SmartisanR2FoundationFramework.jar",
        }
        assert ElementTree.fromstring(package.read(defaults)).find(
            "exception[@package='com.smartisanos.screenrecorder']/permission"
        ).attrib == {"name": "android.permission.POST_NOTIFICATIONS", "fixed": "false"}

    report = {"product": args.product, "device": "trident",
              "ab_partitions": sorted(partitions),
              "verified_members": verified + [library_xml, defaults]}
    if args.require_screencast:
        report["screencast_verified"] = True
    if args.require_held_screenshot:
        report["held_screenshot_verified"] = True
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
