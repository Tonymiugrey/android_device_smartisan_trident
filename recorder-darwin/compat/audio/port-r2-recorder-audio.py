#!/usr/bin/env python3
"""Restore the stock R2 recorder settings and connect its audio modes on Android 15."""

import argparse
from hashlib import file_digest
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
FIRST_MATCHED = HERE.parents[2] / "stock-systemui/first-matched"
sys.path.insert(0, str(FIRST_MATCHED))
from port_r2_gallery import (AAPT, ANDROID, MANIFEST, SIGNATURE, attribute,
                             canonical_smali_digest, name_of, prepare_manifest,
                             set_boolean, use_folder_system_library)
from port_shortcuts_location import JAVA, SMALI, disassemble, edit, replace_once


STOCK_DIGEST = "84db15083e322f265867de2137d6cfe380b7ddb4cf15d8c84e0fbc49cc5ab71c"
RELEASE_DIGEST = "00778d3f74493b9f2a6b7e33837d1ee9e53b68a2a3683fb94c0ce834fe45e837"
PACKAGE = "com.smartisanos.screenrecorder"
SETTINGS = PACKAGE.replace(".", "/") + "/phone/ui/ScreenRecorderSettings"
SETTINGS_ENTRY = Path(PACKAGE.replace(".", "/") + "/extscreen/ExtFloatingViewManager.smali")
SETTINGS_HANDLER = SETTINGS_ENTRY.with_name("ExtFloatingViewManager$1.smali")
TITLE_WINDOW = SETTINGS_ENTRY.parent / "ui/ExtTitleWindow.smali"
SOUND_SETTINGS = Path(PACKAGE.replace(".", "/") + "/SettingConstant.smali")
PERMISSIONS = SOUND_SETTINGS.with_name("permission") / "PermissionsActivity.smali"
BRIDGE = Path(PACKAGE.replace(".", "/")) / "a15"
CAPTURE_ENTRY = BRIDGE / "DarwinConsentActivity.smali"
SAVED_NOTICE = BRIDGE / "DarwinR2SavedNotice.smali"
PHONE_PROFILE = BRIDGE / "DarwinPhoneProfile.smali"
PHONE_ENTRY = BRIDGE / "DarwinStockPhoneEntry.smali"
PHONE_WINDOW = BRIDGE / "DarwinPhoneWindow.smali"
SURFACE_ROLE = BRIDGE / "DarwinPhoneWindow$SurfaceRole.smali"
BRIDGE_NAMES = {"DarwinPhoneProjection", "DarwinPhoneEncoder", "DarwinStagedVideo",
                "DarwinAudioRecording", "DarwinRecorderResources", "DarwinFrontAttachment"}
RESOURCE_LOADER = Path("org/opensmartisanos/gallery/r2/StockGalleryResources.smali")
STOCK_ACTIVITIES = {
    Path(PACKAGE.replace(".", "/") + "/phone/ui/BaseActivity.smali"): "android/app/Activity",
    Path(PACKAGE.replace(".", "/") + "/permission/ActivityPermissionActivity.smali"):
        PACKAGE.replace(".", "/") + "/permission/PermissionsActivity",
}


def update_manifest(root, stock_manifest):
    from frameworks.base.tools.aapt2.Resources_pb2 import XmlNode

    stock = XmlNode.FromString(stock_manifest).element
    app, = [node.element for node in root.child if node.element.name == "application"]
    source, = [node.element for node in stock.child if node.element.name == "application"]
    names = {f"{PACKAGE}.{suffix}" for suffix in (
        "phone.ui.ScreenRecorderSettings", "phone.ui.OptionsActivity",
        "phone.ui.CountDownActivity", "permission.ActivityPermissionActivity")}
    assert not names & {name_of(node.element) for node in app.child}
    for record in source.child:
        if record.element.name == "activity" and name_of(record.element) in names:
            entry = app.child.add()
            entry.CopyFrom(record)
            names.remove(name_of(record.element))
            set_boolean(entry.element, "exported", 0x01010010, False)
    assert not names, names

    for permission in ("RECORD_AUDIO", "FOREGROUND_SERVICE_MICROPHONE", "WRITE_SETTINGS"):
        entry = root.child.add().element
        entry.name = "uses-permission"
        entry.attribute.add(namespace_uri=ANDROID, name="name", resource_id=0x01010003,
                            value=f"android.permission.{permission}")
    service, = [node.element for node in app.child
                if node.element.name == "service"
                and name_of(node.element) == ".a15.DarwinProjectionService"]
    types = attribute(service, "foregroundServiceType")
    assert types.compiled_item.prim.int_hexadecimal_value == 0x20
    types.value = "mediaProjection|microphone"
    types.compiled_item.prim.int_hexadecimal_value = 0xA0
    use_folder_system_library(root)


def adapt_settings(tree):
    settings = tree / (SETTINGS + ".smali")
    # R2 MediaRecorder.getAudioSourceMax() returns 11; stock loopback is max + 1.
    edit(tree / SOUND_SETTINGS, "<clinit>()V", lambda code: replace_once(code,
         "    sget v0, Lcom/smartisanos/screencastsdk/screencast/ScreenCast;->AUDIO_SRC_LOOPBACK:I",
         "    const/16 v0, 0xc"))

    def on_create(code):
        flag = """    const-string v0, "feature_audioo_internal_recording"

    .line 108
    invoke-static {v0}, Lcom/smartisanos/screenrecorder/utils/Utils;->isFeatureEnabled(Ljava/lang/String;)Z

    move-result v0"""
        code = replace_once(code, flag, "    const/4 v0, 0x1")
        register = (f"    invoke-virtual {{p0, v0, p1}}, L{SETTINGS};->"
                    "registerReceiver(Landroid/content/BroadcastReceiver;"
                    "Landroid/content/IntentFilter;)Landroid/content/Intent;")
        assert code.count(register) == 2
        code = code.replace(register,
            f"    const/4 v1, 0x4\n\n    invoke-virtual {{p0, v0, p1, v1}}, L{SETTINGS};->"
            "registerReceiver(Landroid/content/BroadcastReceiver;"
            "Landroid/content/IntentFilter;I)Landroid/content/Intent;")
        content = f"    invoke-virtual {{p0, v0}}, L{SETTINGS};->setContentView(I)V"
        return replace_once(code, content, content + f"\n\n"
            f"    invoke-static {{p0}}, L{BRIDGE}/DarwinRecorderResources;->insetStockSettings(Landroid/app/Activity;)V")

    def existing_permission(code):
        old = "    if-ne v0, v1, :cond_1d"
        return replace_once(code, old, f"""    if-eq v0, v1, :check_record_audio

    sget v1, L{SETTINGS};->RECORD_SOUND_MEDIA:I

    if-ne v0, v1, :cond_1d

    :check_record_audio""")

    def settings_state(code):
        # The R1 product does not include R2's wired Boston service. The original
        # handset branch, including its separate wireless TNT check, remains.
        start = code.index("    .line 408\n")
        stop = code.index("    .line 424\n", start)
        removed = code[start:stop]
        assert "->isBostonConnected()" in removed and "->isVuartConnected()" in removed
        assert code.count(":cond_ae") == 2
        return code[:start] + '    const-string v1, "ScreenRecorderSettings"\n\n' + code[stop:]

    def dock_receiver(code):
        start = code.index("    .line 193\n")
        stop = code.index("    :cond_59\n", start) + len("    :cond_59\n")
        assert "->isBostonConnected()" in code[start:stop]
        assert "->isPcMode(" in code[start:stop]
        return code[:start] + code[stop:]

    edit(settings, "onCreate(Landroid/os/Bundle;)V", on_create)
    edit(settings, "checkSoundPermission()V", existing_permission)
    edit(settings, "onCheckedChanged(Landroid/widget/CompoundButton;Z)V",
         lambda code: replace_once(code,
             f"    invoke-direct {{p0, p2}}, L{SETTINGS};->writeShowTouchesOptions(Z)V\n\n", ""))
    edit(settings, "writeShowTouchesOptions(Z)V", lambda unused: "")
    edit(settings, "updateSettingsState()V", settings_state)
    edit(settings.with_name(settings.stem + "$2.smali"),
         "onReceive(Landroid/content/Context;Landroid/content/Intent;)V", dock_receiver)
    # The settings launch runs in the original hideFloatingView completion.
    # The optional shade collapse requires STATUS_BAR on Android 15 and would
    # throw before the completion is scheduled.
    collapse = """    iget-object v0, p0, Lcom/smartisanos/screenrecorder/extscreen/ExtFloatingViewManager;->mStatusBarManager:Landroid/app/StatusBarManager;

    invoke-virtual {v0}, Landroid/app/StatusBarManager;->collapsePanels()V

"""
    edit(tree / SETTINGS_ENTRY, "settingButtonClick(Z)V",
         lambda code: replace_once(code, collapse, ""))
    disabled_settings = """    iget-object v1, p0, Lcom/smartisanos/screenrecorder/extscreen/ui/ExtTitleWindow;->mBtnBlackSetting:Landroid/widget/CheckBox;

    invoke-virtual {v1, v0}, Landroid/widget/CheckBox;->setEnabled(Z)V

"""
    edit(tree / TITLE_WINDOW, "initBlackLayout(Landroid/view/ViewGroup;)V",
         lambda code: replace_once(code, disabled_settings, ""))
    # Let the original settings message reach its original handler.
    drop_settings_message = re.compile(
        r"    const/16 v1, 0xb\n\n    if-eq v0, v1, :cond_[0-9a-f]+\n\n")

    def allow_settings_message(code):
        code, count = drop_settings_message.subn("", code)
        assert count == 1
        return code

    edit(tree / SETTINGS_HANDLER, "handleMessage(Landroid/os/Message;)V",
         allow_settings_message)
    stock_log = "Lsmartisanos/util/LogTag;->d(Ljava/lang/String;Ljava/lang/String;)V"
    android_log = "Landroid/util/Log;->d(Ljava/lang/String;Ljava/lang/String;)I"
    for path, calls in ((settings, 2), (settings.with_name(settings.stem + "$4.smali"), 1)):
        code = path.read_text()
        assert code.count(stock_log) == calls
        path.write_text(code.replace(stock_log, android_log))
    for member, parent in STOCK_ACTIVITIES.items():
        activity = tree / member
        code = activity.read_text()
        assert ".super L" + parent + ";" in code
        assert " attachBaseContext(" not in code
        activity.write_text(code + f"""
.method protected attachBaseContext(Landroid/content/Context;)V
    .registers 2

    invoke-super {{p0, p1}}, L{parent};->attachBaseContext(Landroid/content/Context;)V

    invoke-static {{p1}}, L{BRIDGE}/DarwinRecorderResources;->install(Landroid/content/Context;)V

    return-void
.end method
""")


def adapt_record_audio_permission(tree):
    activity = f"L{PERMISSIONS.with_suffix('')};"
    path = tree / PERMISSIONS
    field = "r1AudioRationaleAtRequest:Z"
    db = f"L{BRIDGE.parent}/utils/DatabaseUtils;"
    flags = "# instance fields\n"
    path.write_text(replace_once(path.read_text(), flags, flags + f".field private {field}\n\n"))
    read_request = f"""    invoke-virtual {{p1, v0}}, Landroid/content/Intent;->getStringArrayExtra(Ljava/lang/String;)[Ljava/lang/String;

    move-result-object p1
"""
    edit(path, "onCreate(Landroid/os/Bundle;)V", lambda code: replace_once(
        code, read_request, read_request + f"""
    if-eqz p1, :legacy_permission
    array-length v0, p1
    const/4 v1, 0x1
    if-ne v0, v1, :legacy_permission
    const/4 v0, 0x0
    aget-object v0, p1, v0
    const-string v2, "android.permission.RECORD_AUDIO"
    invoke-virtual {{v2, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :legacy_permission

    invoke-virtual {{p0, v2}}, Landroid/app/Activity;->checkSelfPermission(Ljava/lang/String;)I
    move-result v0
    if-nez v0, :request_record_audio
    invoke-direct {{p0, v1}}, {activity}->sendResult(I)V
    return-void

    :request_record_audio
    invoke-virtual {{p0, v2}}, Landroid/app/Activity;->shouldShowRequestPermissionRationale(Ljava/lang/String;)Z
    move-result v0
    iput-boolean v0, p0, {activity}->{field}
    const/16 v0, 0x20d4
    invoke-virtual {{p0, p1, v0}}, Landroid/app/Activity;->requestPermissions([Ljava/lang/String;I)V
    return-void

    :legacy_permission
"""))
    callback = """    invoke-super {p0, p1, p2, p3}, Landroid/app/Activity;->onRequestPermissionsResult(I[Ljava/lang/String;[I)V
"""
    edit(path, "onRequestPermissionsResult(I[Ljava/lang/String;[I)V", lambda code: replace_once(
        code, callback, callback + f"""
    const/16 v0, 0x20d4
    if-ne p1, v0, :legacy_permission
    const/4 v0, 0x0
    const/4 v1, 0x1
    if-eqz p3, :record_audio_denied
    array-length v2, p3
    if-ne v2, v1, :record_audio_denied
    aget v2, p3, v0
    const-string v3, "android.permission.RECORD_AUDIO"
    if-nez v2, :check_record_audio_retry
    invoke-virtual {{p0, v3}}, Landroid/app/Activity;->checkSelfPermission(Ljava/lang/String;)I
    move-result v2
    if-nez v2, :record_audio_denied
    invoke-direct {{p0, v1}}, {activity}->sendResult(I)V
    return-void

    :check_record_audio_retry
    invoke-virtual {{p0, v3}}, Landroid/app/Activity;->shouldShowRequestPermissionRationale(Ljava/lang/String;)Z
    move-result v2
    iget-object p2, p0, {activity}->mDatabase:{db}
    const-string p1, "r1_audio_request_blocked"
    if-nez v2, :record_audio_retryable

    iget-boolean v2, p0, {activity}->{field}
    if-eqz v2, :check_previous_audio_block
    invoke-virtual {{p2, p1, v1}}, {db}->updateValueToDB(Ljava/lang/String;I)I
    goto :record_audio_denied

    :record_audio_retryable
    invoke-virtual {{p2, p1, v0}}, {db}->updateValueToDB(Ljava/lang/String;I)I
    goto :record_audio_denied

    :check_previous_audio_block
    invoke-virtual {{p2, p1, v0}}, {db}->getValueFromDB(Ljava/lang/String;I)I
    move-result v2
    if-ne v2, v1, :record_audio_denied
    invoke-direct {{p0}}, {activity}->showPermissionDialog()V
    return-void

    :record_audio_denied
    invoke-direct {{p0, v0}}, {activity}->sendResult(I)V
    return-void

    :legacy_permission
"""))


def restore_stock_recording_controls(tree):
    manager = f"L{SETTINGS_ENTRY.with_suffix('')};"
    handler = f"L{SETTINGS_HANDLER.with_suffix('')};"
    ui = TITLE_WINDOW.parent
    title = f"L{TITLE_WINDOW.with_suffix('')};"
    # Keep the factory brush and camera messages on the admitted handset panel.
    edit(tree / SETTINGS_HANDLER, "handleMessage(Landroid/os/Message;)V",
         lambda code: replace_once(code, """    const/16 v1, 0x2

    if-eq v0, v1, :cond_134

    const/16 v1, 0x3

    if-eq v0, v1, :cond_134""", f"""    const/16 v1, 0x2

    if-eq v0, v1, :check_phone_controls

    const/16 v1, 0x3

    if-ne v0, v1, :remaining_message_checks

    :check_phone_controls
    iget-object v1, p0, {handler}->this$0:{manager}
    invoke-virtual {{v1}}, {manager}->r1FrontOwnerVisible()Z
    move-result v1
    if-eqz v1, :cond_134

    :remaining_message_checks"""))
    paint = f"L{ui}/ExtPaintWindow;"
    floating = f"L{ui}/ExtFloatingWindow;"
    role = f"L{SURFACE_ROLE.with_suffix('')};"
    paint_field = f"{manager}->mExtPaintWindow:{paint}"
    title_field = f"{manager}->mExtTitleWindow:{title}"
    paint_role = f"{role}->PAINT:{role}"
    roles_method = f"$values()[{role}"

    enum_file = tree / SURFACE_ROLE
    front = f".field public static final enum FRONT_CAMERA:{role}"
    enum_file.write_text(replace_once(enum_file.read_text(), front,
        front + f"\n\n.field public static final enum PAINT:{role}"))
    edit(enum_file, "<clinit>()V", lambda code: replace_once(code,
        f"    invoke-static {{}}, {role}->{roles_method}", f"""    new-instance v0, {role}
    const-string v1, "PAINT"
    const/4 v2, 0x5
    invoke-direct {{v0, v1, v2}}, {role}-><init>(Ljava/lang/String;I)V
    sput-object v0, {paint_role}

    invoke-static {{}}, {role}->{roles_method}"""))
    edit(enum_file, roles_method, lambda code: replace_once(
        replace_once(code, "    .registers 5", "    .registers 6"),
        f"    filled-new-array {{v0, v1, v2, v3, v4}}, [{role}", f"""    sget-object v5, {paint_role}
    filled-new-array/range {{v0 .. v5}}, [{role}"""))

    edit(tree / PHONE_WINDOW, f"stockRole(Ljava/lang/Object;){role}", lambda code: replace_once(
        code, "    :cond_f\n", f"""    :cond_f
    const-class v1, {paint}
    if-ne p0, v1, :not_stock_paint
    sget-object p0, {paint_role}
    return-object p0

    :not_stock_paint
"""))

    # Mount the hidden drawing surface first, below the recorder controls.
    edit(tree / SETTINGS_ENTRY, "r2MountOriginalPhone()Landroid/view/View;",
         lambda code: replace_once(code, f"    new-instance v0, {title}", f"""    new-instance v0, {paint}
    invoke-direct {{v0, v1}}, {paint}-><init>(Landroid/content/Context;)V
    invoke-virtual {{v0}}, {paint}->addWindowView()V
    invoke-virtual {{v0}}, {floating}->r2ActualFloatingView()Landroid/view/View;
    move-result-object v2
    invoke-static {{v0, v2}}, L{BRIDGE}/DarwinPhoneWindow;->phoneStockAccepted(Ljava/lang/Object;Landroid/view/View;)Z
    move-result v3
    if-eqz v3, :no_paint_surface
    iput-object v0, p0, {paint_field}

    :no_paint_surface
    new-instance v0, {title}"""))

    disabled_recording_controls = "    const/4 v0, 0x0\n\n" + "".join(
        f"    iget-object v1, p0, {title}->mBtnRed{control}:Landroid/widget/CheckBox;\n\n"
        "    invoke-virtual {v1, v0}, Landroid/widget/CheckBox;->setEnabled(Z)V\n\n"
        for control in ("Brush", "Camera")
    )
    edit(tree / TITLE_WINDOW, "initRedLayout(Landroid/view/ViewGroup;)V",
         lambda code: replace_once(code, disabled_recording_controls, ""))
    # This product does not initialize the factory analytics cache in the recording service.
    tracker = f"L{BRIDGE.parent}/Tracker;"
    edit(tree / SETTINGS_ENTRY, "openCamera(Z)V",
         lambda code: replace_once(code, f"""    invoke-static {{}}, {tracker}->getInstance(){tracker}

    move-result-object v0

    const-string v1, "A240003"

    invoke-virtual {{v0, v1}}, {tracker}->onEvent(Ljava/lang/String;)V

""", ""))
    edit(tree / SETTINGS_ENTRY, "brushButtonClicked(ZI)V",
         lambda code: replace_once(code, f"""    .line 495
    invoke-static {{}}, {tracker}->getInstance(){tracker}

    move-result-object p2

    const-string v0, "A240004"

    invoke-virtual {{p2, v0}}, {tracker}->onEvent(Ljava/lang/String;)V

""", ""))
    edit(tree / SETTINGS_ENTRY, "brushButtonClicked(ZI)V",
         lambda code: replace_once(code, "    .registers 5\n", f"""    .registers 5

    iget-object v0, p0, {paint_field}
    if-eqz v0, :reject_stock_brush
    if-eqz p1, :allow_stock_brush
    iget-boolean v0, p0, {manager}->mIsRecording:Z
    if-nez v0, :allow_stock_brush

    :reject_stock_brush
    if-eqz p1, :ignore_stock_brush
    iget-object v0, p0, {title_field}
    const/4 v1, 0x0
    invoke-virtual {{v0, v1}}, {title}->brushBtnSetChecked(Z)V
    :ignore_stock_brush
    return-void

    :allow_stock_brush
"""))
    clear = f"""    iget-object v1, p0, {paint_field}
    if-eqz v1, :paint_cleared
    invoke-virtual {{v1}}, {paint}->hide()V
    :paint_cleared
"""
    edit(tree / SETTINGS_ENTRY, "hideFloatingView(I)V", lambda code: replace_once(code,
        "    .line 359\n", clear.replace("v1", "v2") + "\n    .line 359\n"))
    edit(tree / SETTINGS_ENTRY, "uiTurnToIdleInternal()V", lambda code: replace_once(code,
        f"    iput-boolean v0, p0, {manager}->mIsRecording:Z\n",
        f"""    iput-boolean v0, p0, {manager}->mIsRecording:Z
    iput-boolean v0, p0, {manager}->mBrushIsChecked:Z
{clear}    iget-object v1, p0, {title_field}
    invoke-virtual {{v1, v0}}, {title}->brushBtnSetChecked(Z)V
"""))


def adapt_capture_entry(tree):
    activity = tree / CAPTURE_ENTRY

    def defer_request(code):
        start = code.index("    :cond_42\n    :try_start_42")
        end = code.index("    :cond_72\n", start)
        assert "->startActivityForResult(" in code[start:end]
        return code[:start] + "    :cond_42\n    return-void\n\n" + code[end:]

    edit(activity, "onCreate(Landroid/os/Bundle;)V", defer_request)
    edit(activity, "onActivityResult(IILandroid/content/Intent;)V", lambda unused: "")
    request_field = f".field private request:L{BRIDGE}/DarwinCountdown$Request;"
    activity.write_text(replace_once(activity.read_text(), request_field,
                                     request_field + "\n.field private audioPermissionPending:Z") + f"""
.method protected onPostResume()V
    .registers 4

    invoke-super {{p0}}, Landroid/app/Activity;->onPostResume()V
    iget-object v0, p0, L{BRIDGE}/DarwinConsentActivity;->request:L{BRIDGE}/DarwinCountdown$Request;
    if-eqz v0, :done
    iget-object v1, v0, L{BRIDGE}/DarwinCountdown$Request;->resultActivity:Landroid/app/Activity;
    if-ne v1, p0, :done
    iget-boolean v1, v0, L{BRIDGE}/DarwinCountdown$Request;->askSent:Z
    if-nez v1, :done
    iget-boolean v1, p0, L{BRIDGE}/DarwinConsentActivity;->audioPermissionPending:Z
    if-nez v1, :done

    :try_start
    invoke-static {{p0}}, L{BRIDGE}/DarwinPhoneProjection;->requestMissingAudioPermission(Landroid/app/Activity;)Z
    move-result v1
    if-eqz v1, :request_cast
    const/4 v1, 0x1
    iput-boolean v1, p0, L{BRIDGE}/DarwinConsentActivity;->audioPermissionPending:Z
    return-void

    :request_cast
    const/4 v1, 0x1
    iput-boolean v1, v0, L{BRIDGE}/DarwinCountdown$Request;->askSent:Z
    invoke-static {{p0}}, L{BRIDGE}/DarwinPhoneProjection;->request(Landroid/app/Activity;)Landroid/content/Intent;
    move-result-object v1
    if-eqz v1, :abort
    invoke-static {{p0, v0, v1}}, L{BRIDGE}/DarwinCountdown;->enqueue(Landroid/app/Activity;L{BRIDGE}/DarwinCountdown$Request;Landroid/content/Intent;)Z
    move-result v1
    :try_end
    .catch Ljava/lang/RuntimeException; {{:try_start .. :try_end}} :failed
    .catch Ljava/lang/LinkageError; {{:try_start .. :try_end}} :failed
    if-nez v1, :finish
    goto :abort

    :failed
    move-exception v1
    const-string v2, "DarwinScreenCast"
    invoke-static {{v2, v1}}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/Throwable;)I

    :abort
    invoke-static {{v0}}, L{BRIDGE}/DarwinCountdown;->abort(L{BRIDGE}/DarwinCountdown$Request;)V

    :finish
    invoke-virtual {{p0}}, L{BRIDGE}/DarwinConsentActivity;->finish()V

    :done
    return-void
.end method

.method public onRequestPermissionsResult(I[Ljava/lang/String;[I)V
    .registers 6

    invoke-super {{p0, p1, p2, p3}}, Landroid/app/Activity;->onRequestPermissionsResult(I[Ljava/lang/String;[I)V
    invoke-static {{p1}}, L{BRIDGE}/DarwinPhoneProjection;->isAudioPermissionResult(I)Z
    move-result v0
    if-eqz v0, :done
    const/4 v0, 0x0
    iput-boolean v0, p0, L{BRIDGE}/DarwinConsentActivity;->audioPermissionPending:Z
    array-length v1, p3
    if-eqz v1, :denied
    aget v1, p3, v0
    if-eqz v1, :done

    :denied
    iget-object v0, p0, L{BRIDGE}/DarwinConsentActivity;->request:L{BRIDGE}/DarwinCountdown$Request;
    if-eqz v0, :finish
    iget-object v1, v0, L{BRIDGE}/DarwinCountdown$Request;->resultActivity:Landroid/app/Activity;
    if-ne v1, p0, :finish
    invoke-static {{v0}}, L{BRIDGE}/DarwinCountdown;->abort(L{BRIDGE}/DarwinCountdown$Request;)V

    :finish
    invoke-virtual {{p0}}, L{BRIDGE}/DarwinConsentActivity;->finish()V

    :done
    return-void
.end method
""")


def compile_bridge(work, trace_recording_stop):
    stubs = work / "stubs"
    stubs.mkdir()
    # Compile against the stock DEX's public method and field descriptors.
    # The actual implementations remain in the imported APK.
    (stubs / "DatabaseUtils.java").write_text(f"""package {PACKAGE}.utils;
import android.content.Context;
public class DatabaseUtils {{
    public static native DatabaseUtils getInstance(Context context);
    public native int getValueFromDB(String name, int fallback);
}}
""")
    (stubs / "SettingConstant.java").write_text(f"""package {PACKAGE};
public interface SettingConstant {{
    int RECORD_SOUND_NONE = -1;
    int RECORD_SOUND_MIC = 1;
    int RECORD_SOUND_MEDIA = android.media.MediaRecorder.getAudioSourceMax() + 1;
}}
""")
    # Compile-time declaration only. The runtime implementation is in recorder-screencast.patch.
    (stubs / "MediaProjectionManager.java").write_text("""
package android.media.projection;
import android.app.Activity;
import android.content.Intent;
public class MediaProjectionManager {
    public native Intent createSmartisanRecorderResult(Activity activity, boolean showTouches);
    public native MediaProjection getMediaProjection(int resultCode, Intent data);
}
""")
    sdk = Path("prebuilts/sdk/35/public/android.jar")
    java = work / "classes"
    dex = work / "dex"
    java.mkdir()
    dex.mkdir()
    sources = sorted(HERE.glob("Darwin*.java"))
    if trace_recording_stop:
        projection = HERE / "DarwinPhoneProjection.java"
        diagnostic = work / projection.name
        before_release = "        if (session == null || active != session) return;\n"
        diagnostic.write_text(replace_once(projection.read_text(), before_release,
            before_release + '        android.util.Log.i("R1RecorderStop", "projection.close", new Throwable());\n'))
        sources[sources.index(projection)] = diagnostic
    subprocess.run([JAVA.with_name("javac"), "--release", "8", "-proc:none", "-cp", sdk,
                    "-d", java, *sorted(stubs.glob("*.java")),
                    *sources,
                    FIRST_MATCHED / "r2-gallery/StockGalleryResources.java"], check=True)
    subprocess.run(["out/host/linux-x86/bin/d8", "--min-api", "35", "--lib", sdk,
                    "--classpath", java, "--output", dex,
                    *sorted((java / BRIDGE).glob("*.class")),
                    java / RESOURCE_LOADER.with_suffix(".class")], check=True)
    imported = work / "imported"
    disassemble(dex / "classes.dex", imported)
    return imported


def class_digests(tree):
    return {p.relative_to(tree): canonical_smali_digest(p) for p in tree.rglob("*.smali")}


def is_bridge(file):
    return file == RESOURCE_LOADER or (
        file.parent == BRIDGE and file.stem.split("$", 1)[0] in BRIDGE_NAMES)


def adapt_saved_notice(tree):
    # The immutable activity intent opens only the saved clip after the user taps the notice.
    pending_intent = ("Landroid/app/PendingIntent;->getActivity(Landroid/content/Context;I"
                      "Landroid/content/Intent;I")
    edit(tree / SAVED_NOTICE,
         "post(Landroid/content/Context;Landroid/net/Uri;)V",
         lambda code: replace_once(code,
             f"    invoke-static {{p0, v7, v6, v8}}, {pending_intent})Landroid/app/PendingIntent;",
             f"""    invoke-static {{}}, Landroid/app/ActivityOptions;->makeBasic()Landroid/app/ActivityOptions;
    move-result-object v0

    # ActivityOptions.MODE_BACKGROUND_ACTIVITY_START_ALLOWED
    const/4 v1, 0x1
    invoke-virtual {{v0, v1}}, Landroid/app/ActivityOptions;->setPendingIntentCreatorBackgroundActivityStartMode(I)Landroid/app/ActivityOptions;
    invoke-virtual {{v0}}, Landroid/app/ActivityOptions;->toBundle()Landroid/os/Bundle;
    move-result-object v0

    invoke-static {{p0, v7, v6, v8, v0}}, {pending_intent}Landroid/os/Bundle;)Landroid/app/PendingIntent;"""))


def adapt_overlay_lifecycle(tree):
    # AppOps also redispatches the watched operation when another permission changes.
    owner = f"L{PHONE_WINDOW.with_suffix('')};"
    close = f"    invoke-virtual {{p0}}, {owner}->close()V"
    edit(tree / PHONE_WINDOW,
         "lambda$changed$0$com-smartisanos-screenrecorder-a15-DarwinPhoneWindow()V",
         lambda code: replace_once(code, close, f"""    invoke-direct {{p0}}, {owner}->allows()Z
    move-result v0
    if-nez v0, :cond_b

{close}"""))


def defer_front_camera_show(tree):
    manager = f"L{SETTINGS_ENTRY.with_suffix('')};"
    owner = f"L{BRIDGE}/DarwinFrontAttachment$Owner;"
    camera = f"L{BRIDGE}/R1FrontCamera;"
    path = tree / SETTINGS_ENTRY
    interface = f".implements L{BRIDGE}/R1FrontCamera$Owner;"
    path.write_text(replace_once(path.read_text(), interface, interface + f"\n.implements {owner}"))
    edit(path, "r1SetOriginalFront(Z)V", lambda code: replace_once(code, """    if-eqz v1, :cond_2e

    :cond_23""", f"""    if-eqz v1, :cond_2e

    invoke-static {{v2, p0}}, L{BRIDGE}/DarwinFrontAttachment;->showAfterAttach(Landroid/view/View;{owner})Z
    move-result v1
    if-eqz v1, :cond_2e
    return-void

    :cond_23"""))
    title = f"L{TITLE_WINDOW.with_suffix('')};"
    path.write_text(path.read_text() + f"""
.method public showAttachedFront(Landroid/view/View;)V
    .registers 4

    invoke-static {{p1}}, {camera}->stockCameraRootAllowed(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :done

    iget-object v0, p0, {manager}->mExtTitleWindow:{title}
    if-eqz v0, :done
    const/4 v1, 0x1
    invoke-direct {{p0, v1}}, {manager}->openCamera(Z)V
    invoke-virtual {{v0, v1}}, {title}->cameraBtnSetChecked(Z)V

    :done
    return-void
.end method
""")


def replace_bridge(apk, work, destination, trace_recording_stop=False):
    imported = compile_bridge(work, trace_recording_stop)
    countdown = BRIDGE / "DarwinCountdown.smali"
    with ZipFile(apk) as source:
        before = work / "classes.dex"
        before.write_bytes(source.read("classes.dex"))
        tree = work / "stock"
        disassemble(before, tree)
        original = class_digests(tree)
        existing_bridge = {p for p in original if is_bridge(p)}
        replacements = class_digests(imported)
        assert all(is_bridge(p) for p in replacements)
        assert {p.stem for p in replacements if "$" not in p.stem} == (
            BRIDGE_NAMES | {RESOURCE_LOADER.stem})
        for member in existing_bridge - replacements.keys():
            (tree / member).unlink()
        for member in replacements:
            (tree / member).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(imported / member, tree / member)
        adapt_settings(tree)
        adapt_record_audio_permission(tree)
        restore_stock_recording_controls(tree)
        adapt_capture_entry(tree)
        adapt_saved_notice(tree)
        adapt_overlay_lifecycle(tree)
        defer_front_camera_show(tree)
        if trace_recording_stop:
            edit(tree / countdown, f"terminate(L{BRIDGE}/DarwinCountdown$Request;Z)V",
                 lambda code: replace_once(code, "    :cond_b\n", """    :cond_b
    const-string v0, "R1RecorderStop"
    const-string v1, "countdown.terminate"
    new-instance v2, Ljava/lang/Throwable;
    invoke-direct {v2}, Ljava/lang/Throwable;-><init>()V
    invoke-static {v0, v1, v2}, Landroid/util/Log;->i(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

"""))
        # A launcher tap can reopen the idle stock panel hidden by its settings page.
        edit(tree / PHONE_ENTRY, "alreadyOwned(Landroid/app/Service;I)Z",
             lambda code: replace_once(code, "    :cond_c\n    const/4 p0, 0x2", f"""    :cond_c
    const/4 v1, 0x1
    if-ne p1, v1, :check_shortcut
    iget-boolean v1, v0, L{BRIDGE}/DarwinStockPhoneEntry$Launch;->showReceipt:Z
    if-eqz v1, :cond_1c
    invoke-virtual {{v0}}, L{BRIDGE}/DarwinStockPhoneEntry$Launch;->live()Z
    move-result v1
    if-eqz v1, :cond_1c
    iget-object v1, v0, L{BRIDGE}/DarwinStockPhoneEntry$Launch;->panel:L{BRIDGE}/DarwinStockPhoneEntry$Panel;
    invoke-interface {{v1}}, L{BRIDGE}/DarwinStockPhoneEntry$Panel;->showModernFirstTitle()V
    goto :cond_1c

    :check_shortcut
    const/4 p0, 0x2"""))
        # The inherited video profile was silent-only. Audio admission now belongs to the session.
        edit(tree / PHONE_PROFILE,
             f"from(Landroid/view/Display;II)L{BRIDGE}/DarwinR2Mixer$Profile;",
             lambda code: replace_once(code, "    const/4 v1, -0x1\n\n"
                                       "    if-ne p2, v1, :cond_6e\n\n", ""))
        assembled = work / "output.dex"
        subprocess.run([JAVA, "-jar", SMALI / "smali.jar", "a", "-a", "35", "-j", "3",
                        tree, "-o", assembled], check=True)
        readback = work / "readback"
        disassemble(assembled, readback)
        actual = class_digests(readback)
        assert actual.keys() == (original.keys() - existing_bridge) | replacements.keys()
        assert {p for p in original.keys() - existing_bridge
                if original[p] != actual[p]} == {
            Path(SETTINGS + ".smali"), Path(SETTINGS + "$2.smali"),
            Path(SETTINGS + "$4.smali"), SETTINGS_ENTRY, SETTINGS_HANDLER, SOUND_SETTINGS, TITLE_WINDOW,
            CAPTURE_ENTRY, SAVED_NOTICE, PHONE_PROFILE, PHONE_ENTRY, PHONE_WINDOW, SURFACE_ROLE,
            PERMISSIONS,
        } | STOCK_ACTIVITIES.keys() | ({countdown} if trace_recording_stop else set())
        assert all(actual[p] == value for p, value in replacements.items())
        with ZipFile(destination, "x") as result:
            for member in source.infolist():
                assert not SIGNATURE.fullmatch(member.filename)
                content = (assembled.read_bytes() if member.filename == "classes.dex"
                           else source.read(member))
                result.writestr(member, content)
    print(destination, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("stock", type=Path)
    parser.add_argument("--trace-recording-stop", action="store_true",
                        help="record stop call stacks in a diagnostic APK")
    args = parser.parse_args()
    work = Path(os.environ["R1_BUILD_SCRATCH"]) / "r2-recorder-audio"
    work.mkdir()
    with args.stock.open("rb") as source:
        assert file_digest(source, "sha256").hexdigest() == STOCK_DIGEST
    stock_proto = work / "stock-proto.apk"
    subprocess.run([AAPT, "convert", "--output-format", "proto", "-o", stock_proto, args.stock],
                   check=True)
    with ZipFile(stock_proto) as stock:
        stock_manifest = stock.read(MANIFEST)
    manifest_apk = work / args.release.name
    prepare_manifest(args.release, RELEASE_DIGEST,
                     lambda root: update_manifest(root, stock_manifest), manifest_apk)
    destination = Path(os.environ["R1_BUILD_ARTIFACTS"]) / args.release.name
    replace_bridge(manifest_apk, work, destination, args.trace_recording_stop)


if __name__ == "__main__":
    main()
