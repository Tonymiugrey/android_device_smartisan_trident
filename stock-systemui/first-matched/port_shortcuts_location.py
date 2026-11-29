"""Patch reviewed R1 SystemUI, Keyguard and Weather prebuilts through r1-build.py run."""

import argparse
from copy import copy
from hashlib import file_digest
import os
from pathlib import Path
import re
from struct import pack, pack_into, unpack_from
import subprocess
from zipfile import ZipFile


DEVICE = Path("device/smartisan/trident")
JAVA = Path("prebuilts/jdk/jdk21/linux-x86/bin/java")
SMALI = Path("prebuilts/extract-tools/common/smali")
SIGNATURE = re.compile(r"META-INF/(?:MANIFEST\.MF|[^/]+\.(?:SF|RSA|DSA|EC))", re.I)


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"Expected one matching source block: {before}")
    return text.replace(before, after)


def edit(path, method, transform):
    text = path.read_text()
    pattern = re.compile(r"(?ms)^\.method [^\n]* " + re.escape(method) + r"\n.*?^\.end method$")
    match, = pattern.finditer(text)
    path.write_text(text[:match.start()] + transform(match[0]) + text[match.end():])


def phone_intents(body):
    first = body.index('    const-string/jumbo v1, "com.android.contacts"')
    last = body.index('    invoke-virtual {v0, v5}, Landroid/content/Intent;->addFlags(I)', first)
    old = body[first:last]
    assert 'DialtactsActivity' in old and '->setClassName(' in old
    # Keep the two OEM shortcut types and their existing unlock dispatch.
    dial = (
        '    const-string/jumbo v1, "android.intent.action.DIAL"\n\n'
        '    invoke-virtual {v0, v1}, Landroid/content/Intent;->setAction(Ljava/lang/String;)Landroid/content/Intent;\n\n'
        '    const-string/jumbo v1, "tel:"\n\n'
        '    invoke-static {v1}, Landroid/net/Uri;->parse(Ljava/lang/String;)Landroid/net/Uri;\n\n'
        '    move-result-object v1\n\n'
        '    invoke-virtual {v0, v1}, Landroid/content/Intent;->setData(Landroid/net/Uri;)Landroid/content/Intent;\n\n'
    )
    body = body[:first] + dial + body[last:]
    return replace_once(body, '"com.android.contacts"', '"com.android.dialer"')


def torch_feedback(body):
    old = (
        "    const/4 v1, 0x1\n\n"
        "    const/16 v2, 0xf\n\n"
        "    invoke-static {v0, v1, v2}, Lcom/smartisanos/utils/Utils;"
        "->vibrateEffectWithPrivilege(Landroid/content/Context;II)V"
    )
    # Android 15 CLOCK_TICK. Existing sound, switch state and CameraManager path remain.
    new = (
        "    const/4 v1, 0x4\n\n"
        "    invoke-virtual {p0, v1}, Landroid/view/View;->performHapticFeedback(I)Z"
    )
    old_context = (
        "    invoke-virtual {p0}, Lcom/smartisanos/keyguard/widgets/SwitchExTorch;"
        "->getContext()Landroid/content/Context;\n\n    move-result-object v0\n\n"
    )
    return replace_once(replace_once(body, old_context, ""), old, new)


def keyguard(tree):
    root = tree / "com/smartisanos/keyguard"
    edit(root / "KeyguardActivityLauncher.smali", "<clinit>()V", phone_intents)
    edit(root / "widgets/SwitchExTorch.smali", "playSound()V", torch_feedback)


def weather(tree):
    path = tree / "b1.smali"
    source = path.read_text()
    assert "Lc9;-><init>(Lcom/smartisan/weather/MainActivity;Landroid/location/LocationManager;Lfe;)V" in source
    # Fused and network each get 6s before GPS. Leave the platform's entire
    # 30s GPS request window available, with a small margin for dispatch.
    path.write_text(replace_once(source, "const-wide/32 v7, 0x88b8", "const-wide/32 v7, 0xafc8"))


def mistouch_registration(body):
    legacy = (
        "    invoke-virtual {v0, v1, v2}, Landroid/content/Context;"
        "->registerReceiver(Landroid/content/BroadcastReceiver;"
        "Landroid/content/IntentFilter;)Landroid/content/Intent;"
    )
    # Keyguard sends dismissal from the system UID. Keep that path and restrict
    # cross-UID delivery to senders with the existing platform permission.
    modern = (
        '    const-string/jumbo v3, "android.permission.STATUS_BAR_SERVICE"\n\n'
        "    const/4 v4, 0x0\n\n"
        "    const/4 v5, 0x2\n\n"
        "    invoke-virtual/range {v0 .. v5}, Landroid/content/Context;"
        "->registerReceiver(Landroid/content/BroadcastReceiver;Landroid/content/IntentFilter;"
        "Ljava/lang/String;Landroid/os/Handler;I)Landroid/content/Intent;"
    )
    return replace_once(replace_once(body, ".registers 5", ".registers 8"), legacy, modern)


def systemui(tree):
    edit(tree / "statusbar/policy/PreventMistakenlyTouchHelper.smali",
         "<init>(Landroid/content/Context;)V", mistouch_registration)


COMMAND_QUEUE = "com/android/systemui/statusbar/CommandQueue.smali"
SCREENSHOT_TILE = "com/android/systemui/qs/tiles/ScreenshotTile.smali"
SCREENSHOT_LISTENING = "com/android/systemui/qs/tiles/ScreenshotTile$ListeningChange.smali"
GALLERY_FORCE_TOUCH = "com/smartisan/gallery/ui/dI.smali"
GALLERY_ACTIVITY = "com/smartisan/gallery/app/ab.smali"
GALLERY_TRACKER = "smartisanos/app/tracker/Agent.smali"
GALLERY_STATUS_TAP = "com/smartisan/gallery/ui/ez.smali"
GALLERY_GL_ROOT = "com/smartisan/gallery/ui/GLRootView.smali"
GALLERY_INTENT = "smartisanos/api/IntentSmt.smali"
GALLERY_PHONE = "com/android/gallery3d/app/Gallery.smali"
GALLERY_PERMISSIONS = "com/smartisan/gallery/tool/b/d.smali"
GALLERY_INPUT = "com/android/gallery3d/app/o.smali"
GALLERY_MEDIA_SET = "com/smartisan/gallery/data/aY.smali"
GALLERY_CLOUD_OBSERVER = "com/smartisan/gallery/util/H.smali"
GALLERY_NAV_INSETS = "org/opensmartisanos/gallery/local/NavigationInsets.smali"
GALLERY_CONTEXT_MENU = "com/android/gallery3d/app/Z.smali"


def screenshot_tile_listener(tree):
    owner = "Lcom/android/systemui/qs/tiles/ScreenshotTile;"
    listener = "Lcom/android/systemui/qs/tiles/ScreenshotTile$ListeningChange;"
    path = tree / SCREENSHOT_TILE
    path.write_text(replace_once(path.read_text(), ".field private mScreenshoting:Z",
                                 ".field private volatile mScreenshoting:Z"))

    def post_to_ui(body):
        assert "->register(Ljava/lang/Object;I)V" in body and "->unregister(Ljava/lang/Object;)V" in body
        # Keep both changes on the same FIFO, including setListening(false)
        # from QSTile.handleDestroy. The original bus enforces main-thread access.
        return f""".method public setListening(Z)V
    .registers 4
    iget-object v0, p0, {owner}->mUiHandler:Landroid/os/Handler;
    new-instance v1, {listener}
    invoke-direct {{v1, p0, p1}}, {listener}-><init>({owner}Z)V
    invoke-virtual {{v0, v1}}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z
    return-void
.end method

""" + replace_once(body, ".method public setListening(Z)V", ".method final applyListening(Z)V")

    edit(path, "setListening(Z)V", post_to_ui)
    (tree / SCREENSHOT_LISTENING).write_text(f""".class final {listener}
.super Ljava/lang/Object;
.implements Ljava/lang/Runnable;

.field private final tile:{owner}
.field private final enabled:Z

.method constructor <init>({owner}Z)V
    .registers 3
    invoke-direct {{p0}}, Ljava/lang/Object;-><init>()V
    iput-object p1, p0, {listener}->tile:{owner}
    iput-boolean p2, p0, {listener}->enabled:Z
    return-void
.end method

.method public run()V
    .registers 3
    iget-object v0, p0, {listener}->tile:{owner}
    iget-boolean v1, p0, {listener}->enabled:Z
    invoke-virtual {{v0, v1}}, {owner}->applyListening(Z)V
    return-void
.end method
""")


def systemui_shell_command(tree):
    path = tree / COMMAND_QUEUE
    source = path.read_text()
    assert "passThroughShellCommand(" not in source and "mRegistry:" not in source
    # The A15 CommandQueue closes the pipe even when it has no command registry.
    path.write_text(source + """
.method public passThroughShellCommand([Ljava/lang/String;Landroid/os/ParcelFileDescriptor;)V
    .registers 3

    invoke-static {p2}, Llibcore/io/IoUtils;->closeQuietly(Ljava/lang/AutoCloseable;)V

    return-void
.end method
""")


def gallery_force_touch(tree):
    path = tree / GALLERY_FORCE_TOUCH
    source = replace_once(path.read_text(), ".field private Cd:Lsmartisanos/api/ViewSmt;",
                          ".field private mForceTouchThreshold:F")
    owner = "Lcom/smartisan/gallery/ui/dI;"
    source = replace_once(source,
        "    invoke-static {}, Lsmartisanos/api/ViewSmt;->getInstance()Lsmartisanos/api/ViewSmt;\n\n"
        "    move-result-object v0\n\n"
        f"    iput-object v0, p0, {owner}->Cd:Lsmartisanos/api/ViewSmt;",
        "    const/high16 v0, -0x40800000\n\n"
        f"    iput v0, p0, {owner}->mForceTouchThreshold:F")
    original = (
        f"    iget-object v0, p0, {owner}->Cd:Lsmartisanos/api/ViewSmt;\n\n"
        f"    iget-object v1, p0, {owner}->mContext:Landroid/content/Context;\n\n"
        "    invoke-virtual {p1}, Landroid/view/MotionEvent;->getPressure()F\n\n"
        "    move-result v2\n\n"
        "    invoke-virtual {v0, v1, v2}, Lsmartisanos/api/ViewSmt;"
        "->isForceTouch(Landroid/content/Context;F)Z"
    )
    assert source.count(original) == 2
    source = source.replace(original,
        "    invoke-virtual {p1}, Landroid/view/MotionEvent;->getPressure()F\n\n"
        "    move-result v2\n\n"
        f"    invoke-direct {{p0, v2}}, {owner}->r1IsForceTouch(F)Z")
    assert "Lsmartisanos/api/ViewSmt;" not in source
    # Keep the SOS R1 threshold, its lazy cache and its primary-display admission.
    path.write_text(source + f"""
.method private r1IsForceTouch(F)Z
    .registers 5

    const-string v0, "trident"
    sget-object v1, Landroid/os/Build;->DEVICE:Ljava/lang/String;
    invoke-virtual {{v0, v1}}, Ljava/lang/String;->equalsIgnoreCase(Ljava/lang/String;)Z
    move-result v0
    if-eqz v0, :no_force_touch

    iget-object v0, p0, {owner}->mContext:Landroid/content/Context;
    invoke-virtual {{v0}}, Landroid/content/Context;->getDisplay()Landroid/view/Display;
    move-result-object v1
    if-eqz v1, :no_force_touch
    invoke-virtual {{v1}}, Landroid/view/Display;->getDisplayId()I
    move-result v1
    if-nez v1, :no_force_touch

    iget v1, p0, {owner}->mForceTouchThreshold:F
    const/4 v2, 0x0
    cmpg-float v2, v1, v2
    if-gez v2, :check_pressure
    invoke-virtual {{v0}}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;
    move-result-object v0
    const-string v1, "pressure_of_forcetouch"
    const v2, 0x3f19999a
    invoke-static {{v0, v1, v2}}, Landroid/provider/Settings$Global;->getFloat(Landroid/content/ContentResolver;Ljava/lang/String;F)F
    move-result v1
    iput v1, p0, {owner}->mForceTouchThreshold:F

    :check_pressure
    cmpl-float v0, p1, v1
    if-ltz v0, :no_force_touch
    const/4 v0, 0x1
    return v0

    :no_force_touch
    const/4 v0, 0x0
    return v0
.end method
""")


def write_gallery_local_tracker(tree):
    owner = "Lsmartisanos/app/tracker/Agent;"
    methods = (
        "init(Landroid/app/Application;)V",
        "onLaunch()V",
        "onClick(Ljava/lang/String;Ljava/lang/String;)V",
        "onEvent(Ljava/lang/String;)V",
        "onEvent(Ljava/lang/String;Ljava/lang/String;)V",
        "onStatus(Ljava/lang/String;Ljava/lang/String;)V",
        "onStatusDataChanged(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V",
        "flush()V",
    )
    get_instance = f"getInstance(){owner}"
    actual = set()
    for path in tree.rglob("*.smali"):
        actual.update(re.findall(re.escape(owner) + r"->(\S+)", path.read_text()))
    assert actual == {*methods, get_instance}, actual
    # The local Gallery is intentionally offline. Keep the ABI without starting
    # the old statistics service or collecting data.
    target = tree / GALLERY_TRACKER
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x") as out:
        out.write(f""".class public final {owner}
.super Ljava/lang/Object;

.field private static final INSTANCE:{owner}

.method static constructor <clinit>()V
    .registers 1
    new-instance v0, {owner}
    invoke-direct {{v0}}, {owner}-><init>()V
    sput-object v0, {owner}->INSTANCE:{owner}
    return-void
.end method

.method private constructor <init>()V
    .registers 1
    invoke-direct {{p0}}, Ljava/lang/Object;-><init>()V
    return-void
.end method

.method public static {get_instance}
    .registers 1
    sget-object v0, {owner}->INSTANCE:{owner}
    return-object v0
.end method
""")
        for method in methods:
            # The used ABI takes only reference parameters.
            registers = 1 + method.count(";")
            out.write(f"""
.method public {method}
    .registers {registers}
    return-void
.end method
""")
def gallery_local_tracker(tree):
    owner = "Lsmartisanos/app/tracker/Agent;"
    get_instance = f"getInstance(){owner}"
    write_gallery_local_tracker(tree)
    # The local activity deliberately skips the original analytics setup.
    edit(tree / GALLERY_ACTIVITY, f"YF(){owner}", lambda body: replace_once(body,
         f"    iget-object v0, p0, Lcom/smartisan/gallery/app/ab;->Mr:{owner}",
         f"    invoke-static {{}}, {owner}->{get_instance}\n\n"
         "    move-result-object v0"))


def gallery_status_tap(tree):
    event = "Lcom/smartisan/gallery/ui/ez;"
    gl_root = "Lcom/smartisan/gallery/ui/GLRootView;"
    receiver = "Landroid/content/BroadcastReceiver;"
    path = tree / GALLERY_STATUS_TAP

    def listen(body, method, enabled):
        assert ("registerReceiver" if enabled else "unregisterReceiver") in body
        return f""".method public {method}
    .registers 3

    iget-object v0, p0, {event}->FV:Lcom/smartisan/gallery/ui/dj;
    instance-of v1, v0, {gl_root}
    if-eqz v1, :done
    check-cast v0, {gl_root}
    invoke-virtual {{v0, p0}}, {gl_root}->r1{"Set" if enabled else "Clear"}StatusTap({event})V
    const/4 v1, {int(enabled)}
    iput-boolean v1, p0, {event}->FX:Z

    :done
    return-void
.end method"""

    edit(path, "KS()V", lambda body: listen(body, "KS()V", True))
    edit(path, "pause()V", lambda body: listen(body, "pause()V", False))
    original = (tree / "com/smartisan/gallery/ui/gj.smali").read_text()
    on_receive = original.split(".method public onReceive(", 1)[1]
    assert not re.search(r"\bp[12]\b", on_receive)
    path.write_text(path.read_text() + f"""
.method public r1DispatchStatusTap()V
    .registers 4

    iget-boolean v0, p0, {event}->FX:Z
    if-eqz v0, :done
    iget-object v0, p0, {event}->FU:{receiver}
    iget-object v1, p0, {event}->mContext:Landroid/content/Context;
    const/4 v2, 0x0
    invoke-virtual {{v0, v1, v2}}, {receiver}->onReceive(Landroid/content/Context;Landroid/content/Intent;)V

    :done
    return-void
.end method
""")

    path = tree / GALLERY_GL_ROOT
    source = replace_once(path.read_text(), "# instance fields\n",
                          f"# instance fields\n.field private mR1StatusTap:{event}\n")
    assert "dispatchOnStatusBarClick(" not in source
    path.write_text(source + f"""
.method public r1SetStatusTap({event})V
    .registers 2
    iput-object p1, p0, {gl_root}->mR1StatusTap:{event}
    return-void
.end method

.method public r1ClearStatusTap({event})V
    .registers 3
    iget-object v0, p0, {gl_root}->mR1StatusTap:{event}
    if-ne v0, p1, :done
    const/4 v0, 0x0
    iput-object v0, p0, {gl_root}->mR1StatusTap:{event}
    :done
    return-void
.end method

.method public dispatchOnStatusBarClick()V
    .registers 2
    iget-object v0, p0, {gl_root}->mR1StatusTap:{event}
    if-eqz v0, :done
    invoke-virtual {{v0}}, {event}->r1DispatchStatusTap()V
    :done
    return-void
.end method
""")

    target = tree / GALLERY_INTENT
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x") as out:
        out.write(""".class public final Lsmartisanos/api/IntentSmt;
.super Ljava/lang/Object;

.method public static final get_EXTRA_SMARTISAN_ANIM_RESOURCE_ID()Ljava/lang/String;
    .registers 1
    const-string v0, "smartisanos.intent.extra.ANIM_RESOURCE_ID"
    return-object v0
.end method
""")


def gallery_local_permissions(tree):
    def local_launch(body):
        # Use the OEM local branch; leave the cloud helpers available for a later port.
        start = body.index("    .line 125\n")
        checks = body.index("    .line 146\n", start)
        cloud_exit = body.index("    .line 143\n", checks)
        success = body.index("    .line 151\n", cloud_exit)
        cleanup = body[cloud_exit:success].replace("    :cond_55\n", "")
        cleanup = replace_once(cleanup, "    goto :goto_42\n\n", "")
        media = replace_once(body[checks:cloud_exit], "    :goto_42\n", "")
        return body[:start] + cleanup + media + body[success:]

    edit(tree / GALLERY_PHONE, "bmP()Z", local_launch)

    edit(tree / GALLERY_PERMISSIONS, "Ou(Landroid/content/Context;)Z", gallery_media_permission)


def gallery_media_permission(body):
    assert "READ_EXTERNAL_STORAGE" in body and "WRITE_EXTERNAL_STORAGE" in body
    return body.split("\n", 1)[0] + """
    .registers 3

    const/4 v0, 0x0
    if-eqz p0, :done
    const-string v1, "android.permission.READ_MEDIA_IMAGES"
    invoke-virtual {p0, v1}, Landroid/content/Context;->checkSelfPermission(Ljava/lang/String;)I
    move-result v1
    if-eqz v1, :granted
    const-string v1, "android.permission.READ_MEDIA_VIDEO"
    invoke-virtual {p0, v1}, Landroid/content/Context;->checkSelfPermission(Ljava/lang/String;)I
    move-result v1
    if-eqz v1, :granted
    const-string v1, "android.permission.READ_MEDIA_VISUAL_USER_SELECTED"
    invoke-virtual {p0, v1}, Landroid/content/Context;->checkSelfPermission(Ljava/lang/String;)I
    move-result v1
    if-nez v1, :done
    :granted
    const/4 v0, 0x1
    :done
    return v0
.end method"""

def gallery_local_interaction(tree):
    edit(tree / GALLERY_INPUT, "bhU(Landroid/view/MotionEvent;)Z",
         lambda body: replace_once(
             body, "->isGeneratedGesture()Z\n\n    move-result v0",
             "->getFlags()I\n\n    move-result v0\n\n"
             "    # MotionEventFlag.IS_GENERATED_GESTURE in Android 15.\n"
             "    and-int/lit8 v0, v0, 0x8\n"
             "    if-eqz v0, :ordinary\n"
             "    const/4 v0, 0x1\n"
             "    :ordinary"))

    # The OEM rendering, buttons and click handlers all use this capability.
    # Retain the original cloud state and sync operations for a later integration.
    edit(tree / GALLERY_MEDIA_SET, "amF()Z",
         lambda body: replace_once(body, "const/4 v0, 0x1", "const/4 v0, 0x0"))

    def disable_observer_registration(body):
        start = body.index("    .line 28\n")
        assert "->getPackageInfo(" in body[start:]
        return body[:start] + "    return-void\n.end method"

    edit(tree / GALLERY_CLOUD_OBSERVER, "<init>(Landroid/content/Context;)V",
         disable_observer_registration)

    attach = (
        "    invoke-super {p0, p1}, Lcom/smartisan/gallery/app/N;->onCreate(Landroid/os/Bundle;)V\n"
        "\n    invoke-static {p0}, Lorg/opensmartisanos/gallery/local/NavigationInsets;"
        "->install(Landroid/app/Activity;)V\n"
    )
    edit(tree / GALLERY_PHONE, "onCreate(Landroid/os/Bundle;)V",
         lambda body: replace_once(body, attach.split("\n", 1)[0] + "\n", attach))

    path = tree / GALLERY_NAV_INSETS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(""".class public final Lorg/opensmartisanos/gallery/local/NavigationInsets;
.super Ljava/lang/Object;
.implements Landroid/view/View$OnApplyWindowInsetsListener;

.field private final left:I
.field private final top:I
.field private final right:I
.field private final bottom:I

.method private constructor <init>(Landroid/view/View;)V
    .registers 3
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    invoke-virtual {p1}, Landroid/view/View;->getPaddingLeft()I
    move-result v0
    iput v0, p0, Lorg/opensmartisanos/gallery/local/NavigationInsets;->left:I
    invoke-virtual {p1}, Landroid/view/View;->getPaddingTop()I
    move-result v0
    iput v0, p0, Lorg/opensmartisanos/gallery/local/NavigationInsets;->top:I
    invoke-virtual {p1}, Landroid/view/View;->getPaddingRight()I
    move-result v0
    iput v0, p0, Lorg/opensmartisanos/gallery/local/NavigationInsets;->right:I
    invoke-virtual {p1}, Landroid/view/View;->getPaddingBottom()I
    move-result v0
    iput v0, p0, Lorg/opensmartisanos/gallery/local/NavigationInsets;->bottom:I
    return-void
.end method

.method public static install(Landroid/app/Activity;)V
    .registers 3
    const v0, 0x1020002
    invoke-virtual {p0, v0}, Landroid/app/Activity;->findViewById(I)Landroid/view/View;
    move-result-object v0
    if-eqz v0, :done
    new-instance v1, Lorg/opensmartisanos/gallery/local/NavigationInsets;
    invoke-direct {v1, v0}, Lorg/opensmartisanos/gallery/local/NavigationInsets;-><init>(Landroid/view/View;)V
    invoke-virtual {v0, v1}, Landroid/view/View;->setOnApplyWindowInsetsListener(Landroid/view/View$OnApplyWindowInsetsListener;)V
    invoke-virtual {v0}, Landroid/view/View;->requestApplyInsets()V
    :done
    return-void
.end method

.method public onApplyWindowInsets(Landroid/view/View;Landroid/view/WindowInsets;)Landroid/view/WindowInsets;
    .registers 9
    invoke-static {}, Landroid/view/WindowInsets$Type;->navigationBars()I
    move-result v0
    invoke-virtual {p2, v0}, Landroid/view/WindowInsets;->getInsets(I)Landroid/graphics/Insets;
    move-result-object v0

    iget v1, p0, Lorg/opensmartisanos/gallery/local/NavigationInsets;->left:I
    iget v5, v0, Landroid/graphics/Insets;->left:I
    add-int/2addr v1, v5
    iget v2, p0, Lorg/opensmartisanos/gallery/local/NavigationInsets;->top:I
    iget v3, p0, Lorg/opensmartisanos/gallery/local/NavigationInsets;->right:I
    iget v5, v0, Landroid/graphics/Insets;->right:I
    add-int/2addr v3, v5
    iget v4, p0, Lorg/opensmartisanos/gallery/local/NavigationInsets;->bottom:I
    iget v5, v0, Landroid/graphics/Insets;->bottom:I
    add-int/2addr v4, v5
    invoke-virtual {p1, v1, v2, v3, v4}, Landroid/view/View;->setPadding(IIII)V
    return-object p2
.end method
""")


def gallery_context_menu(tree):
    # The framework creates the same anchored popup. Populate it via View's
    # public callback, keeping the stock providers and their action listeners.
    path = tree / GALLERY_CONTEXT_MENU
    owner = "Lcom/android/gallery3d/app/Z;"
    providers = "Lcom/android/gallery3d/app/aa;"
    state = path.read_text()
    state = replace_once(state, '.source "ContextMenuTrigger.java"\n',
                         '.source "ContextMenuTrigger.java"\n\n'
                         '.implements Landroid/view/View$OnCreateContextMenuListener;\n')
    state = replace_once(state, ".field private aUY:Lcom/android/internal/view/menu/MenuPopupHelper;",
                         ".field private aUY:Landroid/app/Activity;\n"
                         ".field private menuProvider:" + providers + "\n"
                         ".field private menuActions:Ljava/util/List;\n"
                         ".field private menuTarget:Ljava/lang/Object;")
    path.write_text(state)

    def open_menu(body):
        end_lookup = body.index("    .line 89\n")
        prefix = body[:end_lookup]
        prefix = replace_once(prefix, "    new-instance v3, Lcom/android/internal/view/menu/ContextMenuBuilder;\n\n"
                              "    invoke-direct {v3, v2}, Lcom/android/internal/view/menu/ContextMenuBuilder;"
                              "-><init>(Landroid/content/Context;)V",
                              f"    invoke-static {{v2}}, {owner}->activityFor(Landroid/content/Context;)Landroid/app/Activity;\n"
                              "    move-result-object v2\n"
                              "    if-eqz v2, :return")
        return prefix + f"""    :cond_21
    invoke-virtual {{v1}}, Landroid/view/View;->isAttachedToWindow()Z
    move-result v0
    if-eqz v0, :return

    iget-object v0, p0, {owner}->aUZ:Landroid/view/View;
    if-ne v0, v1, :open
    iget v0, p0, {owner}->aUW:F
    cmpl-float v0, v0, p2
    if-nez v0, :open
    iget v0, p0, {owner}->aUX:F
    cmpl-float v0, v0, p3
    if-eqz v0, :return

    :open
    invoke-virtual {{p0}}, {owner}->bnf()V
    invoke-virtual {{v1}}, Landroid/view/View;->isLongClickable()Z
    move-result v6
    iput-object p4, p0, {owner}->menuProvider:{providers}
    iput-object v5, p0, {owner}->menuActions:Ljava/util/List;
    iput-object v4, p0, {owner}->menuTarget:Ljava/lang/Object;
    invoke-virtual {{v1, p0}}, Landroid/view/View;->setOnCreateContextMenuListener(Landroid/view/View$OnCreateContextMenuListener;)V

    :try_start
    invoke-virtual {{v1, p2, p3}}, Landroid/view/View;->showContextMenu(FF)Z
    move-result v0
    :try_end
    .catchall {{:try_start .. :try_end}} :on_error

    invoke-direct {{p0, v1, v6}}, {owner}->clearMenuListener(Landroid/view/View;Z)V
    if-eqz v0, :return
    iput-object v2, p0, {owner}->aUY:Landroid/app/Activity;
    iput-object v1, p0, {owner}->aUZ:Landroid/view/View;
    iput p2, p0, {owner}->aUW:F
    iput p3, p0, {owner}->aUX:F

    :return
    return-void

    :on_error
    move-exception v0
    invoke-direct {{p0, v1, v6}}, {owner}->clearMenuListener(Landroid/view/View;Z)V
    throw v0
.end method"""

    edit(path, "bnj(Lcom/smartisan/gallery/ui/aj;FFLcom/android/gallery3d/app/aa;)V", open_menu)
    edit(path, "bnf()V", lambda body: f""".method public bnf()V
    .registers 3
    iget-object v0, p0, {owner}->aUY:Landroid/app/Activity;
    if-eqz v0, :done
    const/4 v1, 0x0
    iput-object v1, p0, {owner}->aUY:Landroid/app/Activity;
    iput-object v1, p0, {owner}->aUZ:Landroid/view/View;
    invoke-virtual {{v0}}, Landroid/app/Activity;->closeContextMenu()V
    :done
    return-void
.end method""")

    with path.open("a") as smali:
        smali.write(f"""

.method private static activityFor(Landroid/content/Context;)Landroid/app/Activity;
    .registers 2
    :unwrap
    instance-of v0, p0, Landroid/app/Activity;
    if-nez v0, :found
    instance-of v0, p0, Landroid/content/ContextWrapper;
    if-eqz v0, :missing
    check-cast p0, Landroid/content/ContextWrapper;
    invoke-virtual {{p0}}, Landroid/content/ContextWrapper;->getBaseContext()Landroid/content/Context;
    move-result-object v0
    if-eq v0, p0, :missing
    move-object p0, v0
    goto :unwrap
    :found
    check-cast p0, Landroid/app/Activity;
    return-object p0
    :missing
    const/4 v0, 0x0
    return-object v0
.end method

.method private clearMenuListener(Landroid/view/View;Z)V
    .registers 4
    const/4 v0, 0x0
    invoke-virtual {{p1, v0}}, Landroid/view/View;->setOnCreateContextMenuListener(Landroid/view/View$OnCreateContextMenuListener;)V
    invoke-virtual {{p1, p2}}, Landroid/view/View;->setLongClickable(Z)V
    iput-object v0, p0, {owner}->menuActions:Ljava/util/List;
    iput-object v0, p0, {owner}->menuProvider:{providers}
    iput-object v0, p0, {owner}->menuTarget:Ljava/lang/Object;
    return-void
.end method

.method public onCreateContextMenu(Landroid/view/ContextMenu;Landroid/view/View;Landroid/view/ContextMenu$ContextMenuInfo;)V
    .registers 15
    iget-object v0, p0, {owner}->menuActions:Ljava/util/List;
    if-eqz v0, :done
    iget-object v1, p0, {owner}->menuProvider:{providers}
    iget-object v2, p0, {owner}->menuTarget:Ljava/lang/Object;
    invoke-interface {{v0}}, Ljava/util/List;->iterator()Ljava/util/Iterator;
    move-result-object v3
    const/4 v4, 0x0
    const/4 v5, 0x0
    const/4 v6, 0x1
    invoke-interface {{p1, v6}}, Landroid/view/Menu;->setGroupDividerEnabled(Z)V

    :next
    invoke-interface {{v3}}, Ljava/util/Iterator;->hasNext()Z
    move-result v6
    if-eqz v6, :done
    invoke-interface {{v3}}, Ljava/util/Iterator;->next()Ljava/lang/Object;
    move-result-object v6
    check-cast v6, Lcom/android/gallery3d/tablet/a;
    invoke-virtual {{v6}}, Lcom/android/gallery3d/tablet/a;->btQ()Ljava/lang/String;
    move-result-object v7
    const-string v8, "smtdivider"
    invoke-virtual {{v8, v7}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v8
    if-nez v8, :divider

    const/4 v8, 0x0
    invoke-interface {{p1, v5, v8, v4, v7}}, Landroid/view/Menu;->add(IIILjava/lang/CharSequence;)Landroid/view/MenuItem;
    move-result-object v9
    invoke-virtual {{v6}}, Lcom/android/gallery3d/tablet/a;->btP()I
    move-result v8
    invoke-interface {{v9, v8}}, Landroid/view/MenuItem;->setIcon(I)Landroid/view/MenuItem;
    invoke-interface {{v1, v4, v2}}, {providers}->bnp(ILjava/lang/Object;)Z
    move-result v8
    invoke-interface {{v9, v8}}, Landroid/view/MenuItem;->setEnabled(Z)Landroid/view/MenuItem;
    new-instance v10, Lcom/android/gallery3d/app/bk;
    invoke-direct {{v10, p0, v1, v4, v2}}, Lcom/android/gallery3d/app/bk;-><init>({owner}{providers}ILjava/lang/Object;)V
    invoke-interface {{v9, v10}}, Landroid/view/MenuItem;->setOnMenuItemClickListener(Landroid/view/MenuItem$OnMenuItemClickListener;)Landroid/view/MenuItem;
    goto :advance

    :divider
    add-int/lit8 v5, v5, 0x1
    :advance
    add-int/lit8 v4, v4, 0x1
    goto :next
    :done
    return-void
.end method
""")

    edit(tree / GALLERY_INPUT, "bhW(Landroid/view/View;Z)V", lambda body: "")


def keyguard_chrome(tree):
    root = tree / "com/smartisanos/keyguard"
    manager = root / "KeyguardViewManager.smali"
    host_type = "Lcom/smartisanos/keyguard/KeyguardViewManager$ViewManagerHost;"
    host_path = root / "KeyguardViewManager$ViewManagerHost.smali"
    # The full-display window already lets the stock layout paint its own bar backgrounds.
    edit(host_path,
         "<init>(Lcom/smartisanos/keyguard/KeyguardViewManager;Landroid/content/Context;)V",
         lambda body: replace_once(
             body, f"    const/4 v0, 0x1\n\n    invoke-virtual {{p0, v0}}, {host_type}"
                   "->setFitsSystemWindows(Z)V",
             f"    const/4 v0, 0x0\n\n    invoke-virtual {{p0, v0}}, {host_type}"
             "->setFitsSystemWindows(Z)V"))
    edit(manager, "initDimens()V", lambda body: replace_once(
         re.sub(r'(?s)    \.line 363\n.*?    \.line 364\n'
                r'    \.local v0, "slideBarOffset":I\n', "    .line 364\n", body, count=1),
         "    add-int/2addr v1, v0\n\n", ""))
    # The stock slide bar owns the bottom edge while keyguard has focus.
    edit(manager, "show(Landroid/os/Bundle;)V", lambda body: replace_once(
         body, f"    const/high16 v3, 0x200000\n\n    invoke-virtual {{v2, v3}}, {host_type}"
               "->setSystemUiVisibility(I)V",
         f"    const v3, 0x201002\n\n    invoke-virtual {{v2, v3}}, {host_type}"
         "->setSystemUiVisibility(I)V"))

    pager = "Lcom/smartisanos/keyguard/widgets/KeyguardViewPager;"
    item = "Lcom/smartisanos/keyguard/widgets/KeyguardViewPager$ItemInfo;"
    pager_path = root / "widgets/KeyguardViewPager.smali"
    pager_path.write_text(pager_path.read_text() + f"""

.method public r1ApplyInitialWallpaperTheme()V
    .registers 4

    iget-object v0, p0, {pager}->mItemWindow:Lcom/smartisanos/keyguard/widgets/KeyguardViewPager$ItemWindow;
    iget-object v0, v0, Lcom/smartisanos/keyguard/widgets/KeyguardViewPager$ItemWindow;->visiblePos:[I
    const/4 v1, 0x0
    aget v1, v0, v1
    if-gez v1, :has_index
    const/4 v1, 0x1
    aget v1, v0, v1
    if-ltz v1, :done

    :has_index
    iget-object v0, p0, {pager}->mItems:Ljava/util/ArrayList;
    invoke-virtual {{v0}}, Ljava/util/ArrayList;->size()I
    move-result v2
    if-ge v1, v2, :done
    invoke-virtual {{v0, v1}}, Ljava/util/ArrayList;->get(I)Ljava/lang/Object;
    move-result-object v0
    check-cast v0, {item}
    invoke-direct {{p0, v0}}, {pager}->setWallpaperTheme({item})V

    :done
    return-void
.end method
""")
    # Pager construction picks the wallpaper before its role and parent are set.
    edit(root / "KeyguardHostView.smali", "onFinishInflate()V",
         lambda body: replace_once(
             body, "    :cond_3d8\n    return-void",
             "    :cond_3d8\n    move-object/from16 v0, p0\n\n"
             f"    iget-object v3, v0, Lcom/smartisanos/keyguard/KeyguardHostView;->mImageKeyguardWall:{pager}\n\n"
             f"    invoke-virtual {{v3}}, {pager}->r1ApplyInitialWallpaperTheme()V\n\n"
             "    return-void"))


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def mobile_data_receiver(tree):
    path = tree / "com/android/systemui/qs/tiles/MobileDataTile.smali"
    owner = "Lcom/android/systemui/qs/tiles/MobileDataTile;"
    action = '    const-string/jumbo v2, "android.intent.action.CLOSE_SYSTEM_DIALOGS"'
    add_action = "    invoke-virtual {v1, v2}, Landroid/content/IntentFilter;->addAction(Ljava/lang/String;)V"
    original = (f"    sget-object v1, {owner}->mIntentFilter:Landroid/content/IntentFilter;\n\n"
                f"{action}\n\n{add_action}\n\n")
    path.write_text(replace_once(path.read_text(), original, ""))
    register = ("    invoke-virtual {v0, v1, v2}, Landroid/content/Context;"
                "->registerReceiver(Landroid/content/BroadcastReceiver;"
                "Landroid/content/IntentFilter;)Landroid/content/Intent;")
    # Keep protected telephony broadcasts in their original registration. Register
    # the close-UI signal separately so telephony can retain its original sender UID.
    edit(path, "setListening(Z)V", lambda body: replace_once(
        replace_once(body, ".registers 5", ".registers 6"), register, register + """

    new-instance v2, Landroid/content/IntentFilter;
    const-string v3, "android.intent.action.CLOSE_SYSTEM_DIALOGS"
    invoke-direct {v2, v3}, Landroid/content/IntentFilter;-><init>(Ljava/lang/String;)V
    const/4 v3, 0x4
    invoke-virtual {v0, v1, v2, v3}, Landroid/content/Context;->registerReceiver(Landroid/content/BroadcastReceiver;Landroid/content/IntentFilter;I)Landroid/content/Intent;"""))


LOCAL_QS_RECEIVERS = ("DndSmartisanTile", "PowerSaveTile", "VpnTile")


def remaining_qs_receivers(tree):
    for tile in LOCAL_QS_RECEIVERS:
        edit(tree / f"com/android/systemui/qs/tiles/{tile}.smali", "setListening(Z)V",
             lambda body: replace_once(
                 body,
                 "    invoke-virtual {v0, v1, v2}, Landroid/content/Context;"
                 "->registerReceiver(Landroid/content/BroadcastReceiver;"
                 "Landroid/content/IntentFilter;)Landroid/content/Intent;",
                 "    invoke-static {v0, v1, v2}, Lcom/android/systemui/r1/SystemReceivers;"
                 "->register(Landroid/content/Context;Landroid/content/BroadcastReceiver;"
                 "Landroid/content/IntentFilter;)Landroid/content/Intent;"))


def status_bar_start(tree):
    path = tree / "com/android/systemui/statusbar/BaseStatusBar.smali"
    signature = ("Landroid/content/BroadcastReceiver;Landroid/content/IntentFilter;"
                 "Ljava/lang/String;Landroid/os/Handler;)Landroid/content/Intent;")

    def split_restart_action(body):
        # Keep the restart action on its existing signature-permission receiver.
        body = replace_once(body, """    .line 929
    const-string/jumbo v2, "com.android.systemui.RESTART_NOTIFICATION_LISTENER"

    move-object/from16 v0, v21

    invoke-virtual {v0, v2}, Landroid/content/IntentFilter;->addAction(Ljava/lang/String;)V

""", "")
        return replace_once(
            body, "    move-object/from16 v0, v24\n\n"
            "    invoke-virtual {v2, v3, v0, v10, v11}, Landroid/content/Context;"
            f"->registerReceiver({signature}",
            "    move-object/from16 v0, v24\n\n"
            "    invoke-static {v2, v3, v0, v10, v11}, Lcom/android/systemui/statusbar/BaseStatusBar;"
            "->r1Sdk35RegisterSelfSignedReceiver(Landroid/content/Context;"
            f"{signature}")

    edit(path, "start()V", split_restart_action)


def bluetooth_audio_start(tree):
    path = tree / ("com/android/systemui/statusbar/phone/"
                   "PhoneStatusBarPolicy$HeadsetServiceListener.smali")
    query = ("    invoke-interface {p2}, Landroid/bluetooth/BluetoothProfile;"
             "->getConnectedDevices()Ljava/util/List;\n\n    move-result-object v0")
    edit(path, "onServiceConnected(ILandroid/bluetooth/BluetoothProfile;)V",
         lambda body: replace_once(body, query,
             "    :try_start_bluetooth\n" + query + """
    :try_end_bluetooth
    .catch Ljava/lang/SecurityException; {:try_start_bluetooth .. :try_end_bluetooth} :permission_denied
    goto :devices_checked

    :permission_denied
    move-exception v0
    const/4 v0, 0x0

    :devices_checked"""))


def declare_systemui_permission(manifest, permission, anchor="android.permission.BLUETOOTH"):
    # This stock AXML uses an unsorted UTF-16 pool with no styles. Append the
    # literal so all existing string and resource map indices stay unchanged.
    xml_type, xml_header, xml_size = unpack_from("<HHI", manifest)
    assert (xml_type, xml_header, xml_size) == (3, 8, len(manifest))
    pool_type, pool_header, pool_size, count, styles, flags, start, style_start = (
        unpack_from("<HH6I", manifest, xml_header))
    assert (pool_type, pool_header, styles, flags, style_start) == (1, 28, 0, 0, 0)
    assert start == pool_header + 4 * count
    pool = manifest[xml_header:xml_header + pool_size]
    strings = {}
    for index in range(count):
        offset, = unpack_from("<I", pool, pool_header + 4 * index)
        units, = unpack_from("<H", pool, start + offset)
        assert units < 0x8000
        strings[pool[start + offset + 2:start + offset + 2 + units * 2].decode("utf-16le")] = index

    assert permission not in strings
    literal = pack("<H", len(permission)) + permission.encode("utf-16le") + b"\0\0"
    new_pool = bytearray(pool[:start] + pack("<I", pool_size - start) + pool[start:] + literal)
    new_pool.extend(b"\0" * (-len(new_pool) % 4))
    pack_into("<I", new_pool, 4, len(new_pool))
    pack_into("<I", new_pool, 8, count + 1)
    pack_into("<I", new_pool, 20, start + 4)

    nodes = manifest[xml_header + pool_size:]
    legacy = strings[anchor]
    inserts = []
    cursor = 0
    while cursor < len(nodes):
        kind, header, size = unpack_from("<HHI", nodes, cursor)
        assert header <= size <= len(nodes) - cursor
        if (kind, header, size) == (0x102, 16, 56):
            name, attr_start, attr_size, attrs = unpack_from("<IHHH", nodes, cursor + 20)
            if (name, attr_start, attr_size, attrs) == (strings["uses-permission"], 20, 20, 1):
                raw, value = unpack_from("<I4xI", nodes, cursor + 44)
                if raw == value == legacy:
                    end = cursor + size
                    assert unpack_from("<HHI", nodes, end) == (0x103, 16, 24)
                    new_node = bytearray(nodes[cursor:end + 24])
                    pack_into("<I", new_node, 44, count)
                    pack_into("<I", new_node, 52, count)
                    inserts.append((end + 24, new_node))
        cursor += size
    (insertion, node), = inserts
    body = new_pool + nodes[:insertion] + node + nodes[insertion:]
    return pack("<HHI", 3, 8, 8 + len(body)) + body


def close_recents_dialogs(tree):
    path = tree / "com/android/systemui/recents/misc/SystemServicesProxy.smali"
    handler = "    .catch Landroid/os/RemoteException; {:try_start_6 .. :try_end_b} :catch_c"
    # A hot-reloaded manifest may still be pending package manager rescan.
    edit(path, "sendCloseSystemWindows(Ljava/lang/String;)V",
         lambda body: replace_once(body, handler, handler + "\n"
             "    .catch Ljava/lang/SecurityException; {:try_start_6 .. :try_end_b} :catch_c"))


def keyguard_status_inset(tree):
    path = tree / "com/smartisanos/keyguard/R1KeyguardWindowContext.smali"
    edit(path, "applyDisplayInsets(Landroid/view/WindowManager$LayoutParams;)V",
         lambda body: replace_once(body,
             "    const/4 v0, 0x0\n\n"
             "    invoke-virtual {p0, v0}, Landroid/view/WindowManager$LayoutParams;->setFitInsetsTypes(I)V",
             """    invoke-static {}, Landroid/view/WindowInsets$Type;->statusBars()I

    move-result v0
    invoke-virtual {p0, v0}, Landroid/view/WindowManager$LayoutParams;->setFitInsetsTypes(I)V"""))


def window_insets_ignore_z_order(tree):
    path = tree / "com/smartisanos/keyguard/R1KeyguardWindowContext.smali"
    edit(path, "applyDisplayInsets(Landroid/view/WindowManager$LayoutParams;)V",
         lambda body: replace_once(body, "    .line 37\n", """    const/4 v0, 0x1
    iput-boolean v0, p0, Landroid/view/WindowManager$LayoutParams;->receiveInsetsIgnoringZOrder:Z

    .line 37
"""))


def systemui_activity_adapters(tree):
    root = tree / "com/android/systemui"
    edit(root / "util/ActivityManagerProxy.smali", "keyguardWaitingForActivityDrawn()V",
         lambda body: replace_once(body,
             "    invoke-interface {v1, v2}, Landroid/view/IWindowManager;"
             "->dismissKeyguard(Lcom/android/internal/policy/IKeyguardDismissCallback;)V",
             "    invoke-interface {v1, v2, v2}, Landroid/view/IWindowManager;"
             "->dismissKeyguard(Lcom/android/internal/policy/IKeyguardDismissCallback;Ljava/lang/CharSequence;)V"))

    edit(root / "recents/RecentsActivity.smali", "bitmapGaussianBlur()Landroid/graphics/drawable/Drawable;",
         lambda body: replace_once(body,
             "    invoke-static {p0}, Lsmartisanos/util/LauncherBackgroundUtils;"
             "->getBackgroundImage(Landroid/content/Context;)Landroid/graphics/Bitmap;\n\n"
             "    move-result-object v0",
             """    invoke-static {p0}, Landroid/app/WallpaperManager;->getInstance(Landroid/content/Context;)Landroid/app/WallpaperManager;
    move-result-object v0

    :try_start_wallpaper
    invoke-virtual {v0}, Landroid/app/WallpaperManager;->getBitmap()Landroid/graphics/Bitmap;
    move-result-object v1
    :try_end_wallpaper
    .catch Ljava/lang/SecurityException; {:try_start_wallpaper .. :try_end_wallpaper} :permission_denied
    if-nez v1, :have_wallpaper
    goto :default_wallpaper

    :permission_denied
    move-exception v1

    :default_wallpaper
    invoke-virtual {v0}, Landroid/app/WallpaperManager;->getBuiltInDrawable()Landroid/graphics/drawable/Drawable;
    move-result-object v1
    instance-of v2, v1, Landroid/graphics/drawable/BitmapDrawable;
    if-nez v2, :builtin_bitmap
    return-object v1

    :builtin_bitmap
    check-cast v1, Landroid/graphics/drawable/BitmapDrawable;
    invoke-virtual {v1}, Landroid/graphics/drawable/BitmapDrawable;->getBitmap()Landroid/graphics/Bitmap;
    move-result-object v1

    :have_wallpaper
    move-object v0, v1"""))


def keyguard_shortcut_finish(tree):
    def retain_hide_delay(body):
        # The result only selects immediate vs. delayed teardown in hide().
        # Preserve the delay when the stock package-lock API is unavailable.
        body = replace_once(
            body, "    invoke-static {}, Lsmartisanos/api/PackageManagerSmt;->getInstance()",
            "    :try_start_package_lock\n"
            "    invoke-static {}, Lsmartisanos/api/PackageManagerSmt;->getInstance()")
        return replace_once(body, "    move-result v2\n\n    return v2\n.end method",
            """    move-result v2
    :try_end_package_lock
    .catch Ljava/lang/NoClassDefFoundError; {:try_start_package_lock .. :try_end_package_lock} :api_unavailable

    return v2

    :api_unavailable
    move-exception v2
    const/4 v2, 0x1
    return v2
.end method""")

    edit(tree / "com/smartisanos/keyguard/KeyguardHostView.smali",
         "isLaunchingLockedApk()Z", retain_hide_delay)


def keyguard_runtime(tree):
    root = tree / "com/smartisanos/keyguard"
    host = "Lcom/smartisanos/keyguard/KeyguardHostView;"
    # Closing a widget must restore the existing pager even on a fresh install
    # where neither of the old wallpaper URI settings is present.
    edit(root / "KeyguardHostView.smali", "updateBackground()V", lambda body: replace_once(
        body, "    .line 2424\n    return-void",
        f"    .line 2424\n    invoke-direct {{p0}}, {host}->updateWallpaperStatus()V\n\n"
        "    return-void"))

    # The existing lockscreen service handles the modern request and applies the
    # current user's normal credential policy.
    edit(root.parent / "utils/Utils.smali", "dismissKeyguardOnNextActivity()V",
         lambda body: replace_once(replace_once(body, ".registers 2", ".registers 3"),
             "    invoke-static {}, Landroid/app/ActivityManagerNative;->getDefault()Landroid/app/IActivityManager;\n\n"
             "    move-result-object v1\n\n"
             "    invoke-interface {v1}, Landroid/app/IActivityManager;->keyguardWaitingForActivityDrawn()V",
             "    invoke-static {}, Landroid/view/WindowManagerGlobal;->getWindowManagerService()Landroid/view/IWindowManager;\n\n"
             "    move-result-object v1\n\n"
             "    const/4 v0, 0x0\n\n"
             "    invoke-interface {v1, v0, v0}, Landroid/view/IWindowManager;"
             "->dismissKeyguard(Lcom/android/internal/policy/IKeyguardDismissCallback;Ljava/lang/CharSequence;)V"))


def keyguard_emergency_resources(tree):
    path = tree / "com/smartisanos/utils/KeyguardLockPatternUtils.smali"
    for method, old_id, resource in (
        ("isEmergencyCallCapable", "0x11200c7", "config_voice_capable"),
        ("isEmergencyCallEnabledWhileSimLocked", "0x1120069",
         "config_enable_emergency_call_while_sim_locked"),
        ("isPukUnlockScreenEnable", "0x112006a", "config_enable_puk_unlock_screen"),
    ):
        edit(path, method + "()Z", lambda body: replace_once(
            body, f"    const v1, {old_id}",
            f"    sget v1, Lcom/android/internal/R$bool;->{resource}:I"))


KEYGUARD_EMERGENCY_LABEL_VIEWS = (
    "KeyguardPINView",
    "KeyguardSimPinView",
    "KeyguardSimPukUnlockView",
    "KeyguardMultiSimPinView",
    "KeyguardMultiSingleSimPinView",
)


def keyguard_quick_item_insets(tree):
    path = tree / "com/smartisanos/keyguard/QuickItemSettingActivity.smali"
    owner = "Lcom/smartisanos/keyguard/QuickItemSettingActivity;"
    edit(path, "onCreate(Landroid/os/Bundle;)V", lambda body: replace_once(
        body, f"""    invoke-virtual {{p0}}, {owner}->getResources()Landroid/content/res/Resources;

    move-result-object v6

    .line 118
    const v7, 0x10501da

    .line 117
    invoke-virtual {{v6, v7}}, Landroid/content/res/Resources;->getDimensionPixelSize(I)I

    move-result v6""", f"""    invoke-virtual {{p0}}, {owner}->getWindowManager()Landroid/view/WindowManager;
    move-result-object v6
    invoke-interface {{v6}}, Landroid/view/WindowManager;->getCurrentWindowMetrics()Landroid/view/WindowMetrics;
    move-result-object v6
    invoke-virtual {{v6}}, Landroid/view/WindowMetrics;->getWindowInsets()Landroid/view/WindowInsets;
    move-result-object v6
    invoke-static {{}}, Landroid/view/WindowInsets$Type;->statusBars()I
    move-result v7
    invoke-virtual {{v6, v7}}, Landroid/view/WindowInsets;->getInsetsIgnoringVisibility(I)Landroid/graphics/Insets;
    move-result-object v6
    iget v6, v6, Landroid/graphics/Insets;->top:I"""))


def keyguard_emergency_label(tree):
    for view in KEYGUARD_EMERGENCY_LABEL_VIEWS:
        path = tree / "com/smartisanos/keyguard" / (view + ".smali")
        edit(path, "updateEmergencyCallState(Z)V", lambda body: replace_once(
            body, "    const v2, 0x1040329",
            "    sget v2, Lcom/android/internal/R$string;->lockscreen_emergency_call:I"))


def keyguard_emergency_button_refresh(tree):
    path = tree / "com/smartisanos/utils/KeyguardLockPatternUtils.smali"

    def platform_resources(body):
        for literal, field in (
            ("const v3, 0x1040329",
             "sget v3, Lcom/android/internal/R$string;->lockscreen_emergency_call:I"),
            ("const v3, 0x1040344",
             "sget v3, Lcom/android/internal/R$string;->lockscreen_return_to_call:I"),
            ("const v0, 0x10804ca",
             "sget v0, Lcom/android/internal/R$drawable;->ic_emergency:I"),
        ):
            body = replace_once(body, literal, field)
        return body

    edit(path, "updateEmergencyCallButtonState(Landroid/widget/TextView;IZZZ)V",
         platform_resources)


def keyguard_pin_key_shadow(tree):
    path = tree / "com/smartisanos/keyguard/KeyguardPINView.smali"
    owner = "Lcom/smartisanos/keyguard/KeyguardPINView;"
    assignment = f"    iput-object v1, p0, {owner}->mKeyboardView:Landroid/widget/RelativeLayout;"
    edit(path, "init()V", lambda body: replace_once(
        body, assignment, assignment + "\n\n"
        f"    invoke-static {{v1}}, {owner}->useOriginalKeyElevation(Landroid/view/View;)V"))
    path.write_text(path.read_text() + f"""

.method private static useOriginalKeyElevation(Landroid/view/View;)V
    .registers 4

    instance-of v0, p0, Landroid/widget/Button;
    if-eqz v0, :group

    const/4 v0, 0x0
    invoke-virtual {{p0, v0}}, Landroid/view/View;->setStateListAnimator(Landroid/animation/StateListAnimator;)V
    invoke-virtual {{p0, v0}}, Landroid/view/View;->setOutlineProvider(Landroid/view/ViewOutlineProvider;)V
    return-void

    :group
    instance-of v0, p0, Landroid/view/ViewGroup;
    if-eqz v0, :done
    check-cast p0, Landroid/view/ViewGroup;
    invoke-virtual {{p0}}, Landroid/view/ViewGroup;->getChildCount()I
    move-result v1
    const/4 v0, 0x0

    :next_key
    if-ge v0, v1, :done
    invoke-virtual {{p0, v0}}, Landroid/view/ViewGroup;->getChildAt(I)Landroid/view/View;
    move-result-object v2
    invoke-static {{v2}}, {owner}->useOriginalKeyElevation(Landroid/view/View;)V
    add-int/lit8 v0, v0, 0x1
    goto :next_key

    :done
    return-void
.end method
""")


def keyguard_status_bar_mode(tree):
    root = tree / "com/smartisanos/keyguard"
    path = root / "KeyguardHostView.smali"
    host = "Lcom/smartisanos/keyguard/KeyguardHostView;"
    pager = "Lcom/smartisanos/keyguard/widgets/KeyguardViewPager;"
    register = ("    invoke-virtual {v1, v4, v3, v5}, Landroid/content/ContentResolver;"
                "->registerContentObserver(Landroid/net/Uri;ZLandroid/database/ContentObserver;)V")
    edit(path, "<init>(Landroid/content/Context;Landroid/util/AttributeSet;)V",
         lambda body: replace_once(body, register + "\n\n    .line 1163",
             register + """

    const-string v4, "3rd_app_status_bar_mode"
    invoke-static {v4}, Landroid/provider/Settings$System;->getUriFor(Ljava/lang/String;)Landroid/net/Uri;
    move-result-object v4
""" + register + "\n\n    .line 1163"))
    edit(root / "KeyguardHostView$22.smali", "onChange(Z)V",
         lambda body: replace_once(body, "    .line 1157\n    return-void",
             f"    invoke-virtual {{v2}}, {host}->refreshR1StatusBarMode()V\n\n"
             "    .line 1157\n    return-void"))
    edit(path, "onAttachedToWindow()V",
         lambda body: replace_once(body, "    .line 4816",
             f"    invoke-virtual {{p0}}, {host}->refreshR1StatusBarMode()V\n\n    .line 4816"))

    source = path.read_text()
    source = replace_once(source,
        ".field private mR1StatusBarPalettePending:Z",
        ".field private mR1ClassicStatusBar:Z\n\n.field private mR1StatusBarPalettePending:Z")
    # On Trident the original header and body share a translating slide layer.
    # Keep its sizes and hit targets as imported. In classic mode extend the
    # first body row into the discarded decorative header, under the live bar.
    source += f"""

.method final refreshR1StatusBarMode()V
    .registers 6

    iget-object v0, p0, {host}->mImageStatusbarBg:{pager}
    if-eqz v0, :done

    iget-object v1, p0, {host}->mContext:Landroid/content/Context;
    invoke-virtual {{v1}}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;
    move-result-object v1
    const-string v2, "3rd_app_status_bar_mode"
    const/4 v3, 0x0
    const/4 v4, -0x2
    invoke-static {{v1, v2, v3, v4}}, Landroid/provider/Settings$System;->getIntForUser(Landroid/content/ContentResolver;Ljava/lang/String;II)I
    move-result v1
    const/4 v2, 0x1
    if-eq v1, v2, :adaptive
    iput-boolean v2, p0, {host}->mR1ClassicStatusBar:Z
    const/4 v1, 0x4
    goto :visibility

    :adaptive
    iput-boolean v3, p0, {host}->mR1ClassicStatusBar:Z
    const/4 v1, 0x0

    :visibility
    invoke-virtual {{v0, v1}}, {pager}->setVisibility(I)V
    invoke-virtual {{p0}}, {host}->invalidate()V

    :done
    return-void
.end method

.method protected dispatchDraw(Landroid/graphics/Canvas;)V
    .registers 10

    invoke-super {{p0, p1}}, Lcom/smartisanos/keyguard/KeyguardViewBase;->dispatchDraw(Landroid/graphics/Canvas;)V

    iget-boolean v0, p0, {host}->mR1ClassicStatusBar:Z
    if-eqz v0, :done

    iget-object v0, p0, {host}->mLayoutTopSlideLayer:Landroid/widget/RelativeLayout;
    iget-object v1, p0, {host}->mKeyguardContent:Landroid/view/View;
    if-eqz v0, :done
    if-eqz v1, :done
    invoke-virtual {{v0}}, Landroid/view/View;->getVisibility()I
    move-result v2
    if-nez v2, :done

    invoke-virtual {{v1}}, Landroid/view/View;->getPaddingTop()I
    move-result v2
    if-lez v2, :done
    invoke-virtual {{v1}}, Landroid/view/View;->getWidth()I
    move-result v3
    if-lez v3, :done
    invoke-virtual {{v0}}, Landroid/view/View;->getY()F
    move-result v4
    invoke-virtual {{v1}}, Landroid/view/View;->getY()F
    move-result v5
    add-float/2addr v4, v5
    invoke-virtual {{v0}}, Landroid/view/View;->getX()F
    move-result v5
    invoke-virtual {{v1}}, Landroid/view/View;->getX()F
    move-result v6
    add-float/2addr v5, v6

    invoke-virtual {{p1}}, Landroid/graphics/Canvas;->save()I
    move-result v6
    invoke-virtual {{p1, v5, v4}}, Landroid/graphics/Canvas;->translate(FF)V
    const/4 v4, 0x0
    invoke-virtual {{p1, v4, v4, v3, v2}}, Landroid/graphics/Canvas;->clipRect(IIII)Z
    move-result v3
    if-eqz v3, :restore
    int-to-float v2, v2
    const/high16 v3, 0x3f800000
    invoke-virtual {{p1, v3, v2}}, Landroid/graphics/Canvas;->scale(FF)V
    neg-float v2, v2
    invoke-virtual {{p1, v4, v2}}, Landroid/graphics/Canvas;->translate(FF)V
    invoke-virtual {{v1, p1}}, Landroid/view/View;->draw(Landroid/graphics/Canvas;)V

    :restore
    invoke-virtual {{p1, v6}}, Landroid/graphics/Canvas;->restoreToCount(I)V

    :done
    return-void
.end method
"""
    path.write_text(source)


def gallery_local_start(tree):
    path = tree / "com/android/gallery3d/app/GalleryAppImpl.smali"
    edit(path, "afx()V", lambda body: replace_once(body,
        "    .line 31\n    invoke-static {p0}, Lcom/android/gallery3d/app/SetWallpaper;"
        "->initialize(Landroid/content/Context;)V\n\n", ""))


GALLERY_ACCESSIBILITY_CLASSES = {
    "com/smartisan/gallery/compat/ExploreByTouchHelper.smali",
    "com/smartisan/gallery/compat/ExploreByTouchHelper-IA.smali",
    "com/smartisan/gallery/compat/ExploreByTouchHelper$ExploreByTouchNodeProvider.smali",
    "com/smartisan/gallery/compat/ExploreByTouchHelper$VirtualIds.smali",
}


def gallery_accessibility(tree):
    # Keep the existing virtual album/photo nodes, with the AOSP helper running
    # inside the app against public SDK APIs instead of calling a hidden class.
    framework = Path("frameworks/base/core/java/com/android/internal/widget/ExploreByTouchHelper.java")
    work = tree.with_name("accessibility")
    classes = work / "classes"
    classes.mkdir(parents=True)
    source = work / framework.name
    code = replace_once(framework.read_text(), "package com.android.internal.widget;",
                        "package com.smartisan.gallery.compat;")
    code = replace_once(code, "import android.util.IntArray;\n", "")
    code = code.replace("IntArray", "VirtualIds")
    code = replace_once(code, "    private VirtualIds mTempArray;",
        """    private VirtualIds mTempArray;

    public static final class VirtualIds {
        private final java.util.ArrayList<Integer> ids = new java.util.ArrayList<>();
        public void add(int id) { ids.add(id); }
        public int get(int index) { return ids.get(index); }
        public int size() { return ids.size(); }
        public void clear() { ids.clear(); }
    }""")
    source.write_text(code)
    sdk = Path("prebuilts/sdk/35/public/android.jar")
    subprocess.run([JAVA.with_name("javac"), "--release", "11", "-cp", sdk,
                    "-d", classes, source], check=True)
    archive = work / "helper.jar"
    subprocess.run([JAVA.with_name("jar"), "cf", archive, "-C", classes, "."], check=True)
    dex = work / "dex"
    dex.mkdir()
    subprocess.run(["out/host/linux-x86/bin/d8", "--lib", sdk, "--min-api", "35",
                    "--output", dex, archive], check=True)
    disassemble(dex / "classes.dex", tree)

    path = tree / "com/smartisan/gallery/app/Q.smali"
    code = path.read_text().replace("Lcom/android/internal/widget/ExploreByTouchHelper;",
                                    "Lcom/smartisan/gallery/compat/ExploreByTouchHelper;")
    code = code.replace("Landroid/util/IntArray;",
                        "Lcom/smartisan/gallery/compat/ExploreByTouchHelper$VirtualIds;")
    path.write_text(code)


KEYGUARD_TOAST_DIR = "com/smartisanos/keyguard"
KEYGUARD_TOAST = f"L{KEYGUARD_TOAST_DIR}/widgets/ToastKeyguard;"
KEYGUARD_TOAST_TN = KEYGUARD_TOAST[:-1] + "$TN;"
KEYGUARD_TOAST_WINDOW = f"L{KEYGUARD_TOAST_DIR}/widgets/R1KeyguardToastWindow;"
KEYGUARD_TOAST_FILES = {
    f"{KEYGUARD_TOAST_DIR}/{name}.smali" for name in (
        "KeyguardViewManager", "KeyguardViewManager$ViewManagerHost",
        "widgets/ToastKeyguard", "widgets/ToastKeyguard$TN", "widgets/ToastKeyguard$TN$2",
        "widgets/R1TorchLowBatteryNotice",
    )
}


def keyguard_toast_window(tree):
    work = tree.parent
    source = DEVICE / "stock-systemui/first-matched/R1KeyguardToastWindow.java"
    sdk = Path("prebuilts/sdk/35/public/android.jar")
    classes = work / "toast-classes"
    dex = work / "toast-dex"
    classes.mkdir()
    dex.mkdir()
    subprocess.run([JAVA.with_name("javac"), "--release", "11", "-cp", sdk,
                    "-d", classes, source], check=True)
    helper = next(classes.rglob("R1KeyguardToastWindow.class"))
    subprocess.run(["out/host/linux-x86/bin/d8", "--lib", sdk, "--min-api", "35",
                    "--output", dex, helper], check=True)
    disassemble(dex / "classes.dex", tree)

    base = tree / KEYGUARD_TOAST_DIR
    toast = base / "widgets/ToastKeyguard.smali"
    tn = base / "widgets/ToastKeyguard$TN.smali"
    hide = base / "widgets/ToastKeyguard$TN$2.smali"
    low_battery = base / "widgets/R1TorchLowBatteryNotice.smali"
    low_battery.write_text(replace_once(low_battery.read_text(),
        ".method private static background(", ".method static background("))

    def replace_method(path, signature, instructions):
        edit(path, signature, lambda old: old.split("\n", 1)[0] + "\n"
             + instructions.strip("\n") + "\n.end method")

    def default_offset(old):
        start = old.index("    invoke-virtual {p1}, Landroid/content/Context;->getResources()")
        end = old.index("    move-result v1", start)
        return old[:start] + (
            f"    invoke-static {{p1}}, {KEYGUARD_TOAST_WINDOW}->"
            "defaultYOffset(Landroid/content/Context;)I\n\n"
        ) + old[end:]

    edit(toast, "<init>(Landroid/content/Context;)V", default_offset)
    replace_method(toast, "isShow()Z", f"""
    .registers 1
    invoke-static {{}}, {KEYGUARD_TOAST_WINDOW}->isShowing()Z
    move-result v0
    return v0""")
    replace_method(toast, "makeText(Landroid/content/Context;Ljava/lang/CharSequence;I)"
                   + KEYGUARD_TOAST, f"""
    .registers 5
    new-instance v0, {KEYGUARD_TOAST}
    invoke-direct {{v0, p0}}, {KEYGUARD_TOAST}-><init>(Landroid/content/Context;)V
    invoke-static {{p0}}, L{KEYGUARD_TOAST_DIR}/widgets/R1TorchLowBatteryNotice;->background(Landroid/content/Context;)Landroid/graphics/drawable/Drawable;
    move-result-object v1
    invoke-static {{p0, p1, v1}}, {KEYGUARD_TOAST_WINDOW}->makeContent(Landroid/content/Context;Ljava/lang/CharSequence;Landroid/graphics/drawable/Drawable;)Landroid/view/View;
    move-result-object v1
    iput-object v1, v0, {KEYGUARD_TOAST}->mNextView:Landroid/view/View;
    iput p2, v0, {KEYGUARD_TOAST}->mDuration:I
    return-object v0""")
    replace_method(toast, "show()V", f"""
    .registers 8
    iget-object v1, p0, {KEYGUARD_TOAST}->mNextView:Landroid/view/View;
    if-nez v1, :enqueue
    new-instance v0, Ljava/lang/RuntimeException;
    const-string v1, "setView must have been called"
    invoke-direct {{v0, v1}}, Ljava/lang/RuntimeException;-><init>(Ljava/lang/String;)V
    throw v0

    :enqueue
    iget-object v3, p0, {KEYGUARD_TOAST}->mTN:{KEYGUARD_TOAST_TN}
    iput-object v1, v3, {KEYGUARD_TOAST_TN}->mNextView:Landroid/view/View;
    invoke-static {{}}, {KEYGUARD_TOAST_WINDOW}->epoch()I
    move-result v1
    iput v1, v3, {KEYGUARD_TOAST_TN}->mWindowEpoch:I
    iget-object v5, p0, {KEYGUARD_TOAST}->mContext:Landroid/content/Context;
    invoke-virtual {{v5}}, Landroid/content/Context;->getPackageName()Ljava/lang/String;
    move-result-object v1
    invoke-static {{v5}}, {KEYGUARD_TOAST_WINDOW}->displayId(Landroid/content/Context;)I
    move-result v6
    const/4 v5, 0x1
    invoke-virtual {{v3}}, {KEYGUARD_TOAST_TN}->asBinder()Landroid/os/IBinder;
    move-result-object v2
    iget v4, p0, {KEYGUARD_TOAST}->mDuration:I
    invoke-static {{}}, {KEYGUARD_TOAST}->getService()Landroid/app/INotificationManager;
    move-result-object v0
    if-eqz v0, :done
    :try_start
    invoke-interface/range {{v0 .. v6}}, Landroid/app/INotificationManager;->enqueueToast(Ljava/lang/String;Landroid/os/IBinder;Landroid/app/ITransientNotification;IZI)Z
    :try_end
    .catch Landroid/os/RemoteException; {{:try_start .. :try_end}} :remote
    :done
    return-void
    :remote
    move-exception v0
    return-void""")
    replace_method(toast, "cancel()V", f"""
    .registers 5
    iget-object v3, p0, {KEYGUARD_TOAST}->mTN:{KEYGUARD_TOAST_TN}
    invoke-static {{}}, {KEYGUARD_TOAST}->getService()Landroid/app/INotificationManager;
    move-result-object v0
    if-eqz v0, :local
    iget-object v1, p0, {KEYGUARD_TOAST}->mContext:Landroid/content/Context;
    invoke-virtual {{v1}}, Landroid/content/Context;->getPackageName()Ljava/lang/String;
    move-result-object v1
    invoke-virtual {{v3}}, {KEYGUARD_TOAST_TN}->asBinder()Landroid/os/IBinder;
    move-result-object v2
    :try_start
    invoke-interface {{v0, v1, v2}}, Landroid/app/INotificationManager;->cancelToast(Ljava/lang/String;Landroid/os/IBinder;)V
    :try_end
    .catch Landroid/os/RemoteException; {{:try_start .. :try_end}} :remote
    return-void
    :remote
    move-exception v0
    :local
    invoke-virtual {{v3}}, {KEYGUARD_TOAST_TN}->hide()V
    return-void""")

    tn.write_text(replace_once(tn.read_text(), ".field mX:I\n", ".field mWindowEpoch:I\n\n.field mX:I\n"))
    replace_method(tn, "handleHide()V", f"""
    .registers 3
    iget-object v0, p0, {KEYGUARD_TOAST_TN}->mView:Landroid/view/View;
    if-eqz v0, :done
    invoke-static {{v0}}, {KEYGUARD_TOAST_WINDOW}->remove(Landroid/view/View;)V
    const/4 v1, 0x0
    iput-object v1, p0, {KEYGUARD_TOAST_TN}->mView:Landroid/view/View;
    :done
    return-void""")

    def attach_to_owner_window(old):
        start = old.index("    .line 408\n")
        end = old.index("    invoke-static {}, Lcom/smartisanos/utils/KeyguardUtils;->isSmartisanCharger()", start)
        old = old[:start] + "    if-eqz v7, :cond_db\n\n" + old[end:]
        start = old.index("    :goto_c0\n")
        end = old.index("    invoke-direct {p0}, " + KEYGUARD_TOAST_TN + "->trySendAccessibilityEvent()", start)
        old = old[:start] + f"""    :goto_c0
    iget-object v7, p0, {KEYGUARD_TOAST_TN}->mView:Landroid/view/View;
    iget-object v8, p0, {KEYGUARD_TOAST_TN}->mParams:Landroid/view/WindowManager$LayoutParams;
    iget v9, p0, {KEYGUARD_TOAST_TN}->mWindowEpoch:I
    invoke-static {{v7, v8, v9}}, {KEYGUARD_TOAST_WINDOW}->present(Landroid/view/View;Landroid/view/WindowManager$LayoutParams;I)Z
    move-result v7
    if-nez v7, :presented
    const/4 v7, 0x0
    iput-object v7, p0, {KEYGUARD_TOAST_TN}->mView:Landroid/view/View;
    goto :cond_db

    :presented
""" + old[end:]
        return old.replace("    .end local v1    # \"context\":Landroid/content/Context;\n", "").replace(
            "    .restart local v1    # \"context\":Landroid/content/Context;\n", "")

    edit(tn, "handleShow()V", attach_to_owner_window)
    replace_method(hide, "run()V", f"""
    .registers 2
    iget-object v0, p0, L{KEYGUARD_TOAST_DIR}/widgets/ToastKeyguard$TN$2;->this$1:{KEYGUARD_TOAST_TN}
    invoke-virtual {{v0}}, {KEYGUARD_TOAST_TN}->handleHide()V
    return-void""")
    edit(base / "KeyguardViewManager$ViewManagerHost.smali",
         "<init>(Lcom/smartisanos/keyguard/KeyguardViewManager;Landroid/content/Context;)V",
         lambda old: replace_once(old, "    return-void", (
             f"    invoke-static {{p0}}, {KEYGUARD_TOAST_WINDOW}->setKeyguardRoot(Landroid/view/View;)V\n"
             "    return-void")))
    for method in ("hide()V", "onScreenTurnedOff()V"):
        edit(base / "KeyguardViewManager.smali", method,
             lambda old: replace_once(old, "    .prologue\n",
                 f"    .prologue\n    invoke-static {{}}, {KEYGUARD_TOAST_WINDOW}->onKeyguardHidden()V\n"))


RECORDER_CONSENT = "com/smartisanos/screenrecorder/a15/DarwinConsentActivity"
RECORDER_SAVED_NOTICE_FILES = {
    "com/smartisanos/screenrecorder/ScreenRecorderService.smali",
    "com/smartisanos/screenrecorder/a15/DarwinR2SavedNotice.smali",
    "com/smartisanos/screenrecorder/extscreen/ExtFloatingViewManager.smali",
}


def recorder_consent_identity(tree):
    # The explicit system MediaProjection activity reads the requester's UID and
    # package through getLaunchedFrom*(). Keep the same Activity result receiver.
    owner = f"L{RECORDER_CONSENT};"
    start = f"    invoke-virtual {{p0, p1, v0}}, {owner}->startActivityForResult(Landroid/content/Intent;I)V"
    def share_identity(old):
        old = replace_once(old, "    .registers 4\n", "    .registers 5\n")
        return replace_once(old, start, f"""    invoke-static {{}}, Landroid/app/ActivityOptions;->makeBasic()Landroid/app/ActivityOptions;
    move-result-object v1
    const/4 v2, 0x1
    invoke-virtual {{v1, v2}}, Landroid/app/ActivityOptions;->setShareIdentityEnabled(Z)Landroid/app/ActivityOptions;
    invoke-virtual {{v1}}, Landroid/app/ActivityOptions;->toBundle()Landroid/os/Bundle;
    move-result-object v1
    invoke-virtual {{p0, p1, v0, v1}}, {owner}->startActivityForResult(Landroid/content/Intent;ILandroid/os/Bundle;)V""")

    edit(tree / f"{RECORDER_CONSENT}.smali", "onCreate(Landroid/os/Bundle;)V", share_identity)


def recorder_saved_notice(tree):
    patch = DEVICE / "recorder-darwin/compat/patches/r2-a15-saved-notification.patch"
    subprocess.run(["git", "apply", "--whitespace=nowarn", patch.resolve()],
                   cwd=tree, check=True)


def systemui_toast_shade_recents(tree):
    base = tree / "com/android/systemui"
    artwork = base / "statusbar/r1toast/OriginalArtwork.smali"

    def keep_artwork_padding(body):
        first = body.index("    invoke-virtual {p1}, Landroid/view/View;->getPaddingStart()I")
        last = body.index("    const p0, -0xd6dadf", first)
        return body[:first] + (
            "    invoke-virtual {p1, p0}, Landroid/view/View;"
            "->setBackground(Landroid/graphics/drawable/Drawable;)V\n\n"
        ) + body[last:]

    edit(artwork, "apply(Landroid/content/Context;Landroid/view/View;)V", keep_artwork_padding)

    shade = base / "statusbar/phone/NotificationPanelView.smali"

    def start_in_normal_shade(body):
        anchor = ("    iput-object v0, p0, Lcom/android/systemui/statusbar/phone/"
                  "NotificationPanelView;->mBlurLayout:Lcom/android/systemui/statusbar/phone/BlurLayout;")
        return replace_once(body, anchor, anchor + """

    iget v1, p0, Lcom/android/systemui/statusbar/phone/NotificationPanelView;->mStatusBarState:I
    const/4 v0, 0x0
    invoke-direct {p0, v1, v0, v0}, Lcom/android/systemui/statusbar/phone/NotificationPanelView;->r1ShadeBackdropState(IZZ)V""")

    edit(shade, "onFinishInflate()V", start_in_normal_shade)
    edit(base / "util/ActivityManagerProxy.smali", "supportsMultiWindow(Landroid/content/Context;)Z",
         lambda body: replace_once(body,
             "    invoke-static {p0}, Landroid/app/ActivityManager;->supportsMultiWindow(Landroid/content/Context;)Z",
             "    invoke-static {}, Lcom/android/systemui/recents/r1/ModernTasks;->shellSplitAvailable()Z"))



def fix_shade_inflate_registers(tree):
    path = tree / "com/android/systemui/statusbar/phone/NotificationPanelView.smali"
    edit(path, "onFinishInflate()V", lambda body: replace_once(body,
        """    const/4 p0, 0x0

    invoke-direct {p0, v1, p0, p0}, Lcom/android/systemui/statusbar/phone/NotificationPanelView;->r1ShadeBackdropState(IZZ)V""",
        """    const/4 v0, 0x0

    invoke-direct {p0, v1, v0, v0}, Lcom/android/systemui/statusbar/phone/NotificationPanelView;->r1ShadeBackdropState(IZZ)V"""))

    path = tree / "com/android/systemui/recents/misc/SystemServicesProxy.smali"
    edit(path, "getThumbnail(IZZZ)Lcom/android/systemui/recents/model/ThumbnailData;",
         lambda body: replace_once(body, """    const/4 v2, 0x1

    sget-object v3, Landroid/graphics/Bitmap$Config;->ARGB_8888:Landroid/graphics/Bitmap$Config;

    invoke-static {v2, v2, v3}, Landroid/graphics/Bitmap;->createBitmap(IILandroid/graphics/Bitmap$Config;)Landroid/graphics/Bitmap;

    move-result-object v1

    const v2, -0xccc7c3

    invoke-virtual {v1, v2}, Landroid/graphics/Bitmap;->eraseColor(I)V""", """    iget-object v1, p0, Lcom/android/systemui/recents/misc/SystemServicesProxy;->mContext:Landroid/content/Context;

    invoke-static {v1, v4, v4, v4}, Lcom/android/systemui/util/GenericUtil;->getPrivacyThumbnail(Landroid/content/Context;Ljava/lang/String;IZ)Landroid/graphics/Bitmap;

    move-result-object v1"""))


def panel_bottom_insets(tree):
    base = tree / "com/android/systemui"
    handle = base / "statusbar/phone/CloseDragHandle.smali"
    recents = base / "recents/views/RecentsView.smali"

    edit(recents, "getStackActionButtonBoundsFromStackLayout()Landroid/graphics/Rect;",
         lambda body: replace_once(body, "    .line 788\n    return-object v0", """    invoke-virtual {p0}, Landroid/view/View;->getRootWindowInsets()Landroid/view/WindowInsets;
    move-result-object v1
    if-eqz v1, :done_clamp

    invoke-static {}, Landroid/view/WindowInsets$Type;->navigationBars()I
    move-result v2
    invoke-virtual {v1, v2}, Landroid/view/WindowInsets;->getInsets(I)Landroid/graphics/Insets;
    move-result-object v1
    iget v1, v1, Landroid/graphics/Insets;->bottom:I
    if-lez v1, :done_clamp

    invoke-virtual {p0}, Landroid/view/View;->getHeight()I
    move-result v2
    sub-int/2addr v2, v1
    iget v3, v0, Landroid/graphics/Rect;->bottom:I
    sub-int/2addr v2, v3
    if-gez v2, :done_clamp

    const/4 v1, 0x0
    invoke-virtual {v0, v1, v2}, Landroid/graphics/Rect;->offset(II)V
    :done_clamp
    .line 788
    return-object v0"""))

    helper = ("    invoke-direct {p0}, Lcom/android/systemui/statusbar/phone/"
              "CloseDragHandle;->r1KeepTabsAboveNavigation()V\n\n")
    edit(handle, "onLayout(ZIIII)V",
         lambda body: replace_once(body, "    .line 55", helper + "    .line 55"))
    edit(handle, "updateHandleView()V", lambda body: replace_once(
        body, "    :goto_1e\n    return-void", "    :goto_1e\n" + helper + "    return-void"))
    handle.write_text(handle.read_text() + """

.method private r1KeepTabsAboveNavigation()V
    .registers 8

    const v0, 0x7f12021c
    invoke-virtual {p0, v0}, Landroid/view/View;->findViewById(I)Landroid/view/View;
    move-result-object v0
    if-eqz v0, :done

    invoke-virtual {p0}, Landroid/view/View;->getRootWindowInsets()Landroid/view/WindowInsets;
    move-result-object v1
    if-eqz v1, :done

    invoke-static {}, Landroid/view/WindowInsets$Type;->navigationBars()I
    move-result v2
    invoke-virtual {v1, v2}, Landroid/view/WindowInsets;->getInsets(I)Landroid/graphics/Insets;
    move-result-object v1
    iget v1, v1, Landroid/graphics/Insets;->bottom:I
    const/4 v2, 0x0
    if-lez v1, :apply

    invoke-virtual {p0}, Landroid/view/View;->getRootView()Landroid/view/View;
    move-result-object v3
    invoke-virtual {v3}, Landroid/view/View;->getHeight()I
    move-result v3
    sub-int/2addr v3, v1

    const/4 v4, 0x2
    new-array v4, v4, [I
    invoke-virtual {v0, v4}, Landroid/view/View;->getLocationInWindow([I)V
    const/4 v5, 0x1
    aget v4, v4, v5
    invoke-virtual {v0}, Landroid/view/View;->getHeight()I
    move-result v5
    add-int/2addr v4, v5
    invoke-virtual {v0}, Landroid/view/View;->getTranslationY()F
    move-result v5
    invoke-static {v5}, Ljava/lang/Math;->round(F)I
    move-result v5
    sub-int/2addr v4, v5
    sub-int/2addr v3, v4
    invoke-static {v2, v3}, Ljava/lang/Math;->min(II)I
    move-result v2

    :apply
    int-to-float v2, v2
    invoke-virtual {v0, v2}, Landroid/view/View;->setTranslationY(F)V
    :done
    return-void
.end method
""")


def restore_shade_handle_layout(tree):
    handle = tree / "com/android/systemui/statusbar/phone/CloseDragHandle.smali"
    for method in ("onLayout(ZIIII)V", "updateHandleView()V"):
        edit(handle, method, lambda body: replace_once(
            body,
            "    invoke-direct {p0}, Lcom/android/systemui/statusbar/phone/"
            "CloseDragHandle;->r1KeepTabsAboveNavigation()V\n\n",
            ""))
    body = handle.read_text()
    marker = ".method private r1KeepTabsAboveNavigation()V\n"
    start = body.index(marker)
    end = body.index(".end method\n\n", start) + len(".end method\n\n")
    handle.write_text(body[:start] + body[end:])


def recents_icon_blur(tree):
    path = tree / "com/android/systemui/recents/views/HolographicOutlineHelper.smali"
    before = """    sget-object v4, Landroid/graphics/BlurMaskFilter$Quality;->HIGH_QUALITY:Landroid/graphics/BlurMaskFilter$Quality;

    .line 73
    invoke-static {v2, v3, v4}, Lcom/android/systemui/util/SmartisanApi;->createBlurMaskFilter(FLandroid/graphics/BlurMaskFilter$Blur;Landroid/graphics/BlurMaskFilter$Quality;)Landroid/graphics/BlurMaskFilter;

    move-result-object v12"""
    after = """    .line 73
    new-instance v12, Landroid/graphics/BlurMaskFilter;
    invoke-direct {v12, v2, v3}, Landroid/graphics/BlurMaskFilter;-><init>(FLandroid/graphics/BlurMaskFilter$Blur;)V"""
    path.write_text(replace_once(path.read_text(), before, after))


def add_recents_blur_library(systemui_apk, keyguard_apk, artifacts):
    assert digest(systemui_apk) == "2b0f5bf5964e1352af3ea0051db07d2e6ba0bcbb4ae28b7820c241aa70a1fdcc"
    assert digest(keyguard_apk) == "512563bc679d9613db79e203cf4debde8e14a5ba22b0746fa02b495b8ace59d8"
    lib = "lib/arm64-v8a/libjni_smartiperformance.so"
    candidate = artifacts / systemui_apk.name
    with ZipFile(keyguard_apk) as keyguard:
        adapted_library = keyguard.read(lib)
    with ZipFile(systemui_apk) as original:
        assert lib not in original.namelist()
        with ZipFile(candidate, "x") as target:
            for info in original.infolist():
                if not SIGNATURE.fullmatch(info.filename):
                    target.writestr(copy(info), original.read(info))
            target.writestr(lib, adapted_library)
        with ZipFile(candidate) as target:
            names = {n for n in original.namelist() if not SIGNATURE.fullmatch(n)}
            assert set(target.namelist()) == names | {lib}
            assert all(original.read(n) == target.read(n) for n in names)
            assert target.read(lib) == adapted_library
    print(digest(candidate), candidate, flush=True)


def disassemble(dex, out):
    subprocess.run([JAVA, "-Xmx800m", "-jar", SMALI / "baksmali.jar",
                    "d", "-a", "35", "-j", "3", dex, "-o", out], check=True)


def prepare(source, expected_sha, transform, changed, artifacts, output, manifest_patch=None,
            added=frozenset(), dex_entry="classes.dex", smali_digest=digest):
    if digest(source) != expected_sha:
        raise ValueError(f"Unexpected input APK: {source}")
    work = output / source.stem
    work.mkdir()
    with ZipFile(source) as original:
        (work / "before.dex").write_bytes(original.read(dex_entry))
    tree = work / "smali"
    disassemble(work / "before.dex", tree)
    before = {p.relative_to(tree): smali_digest(p) for p in tree.rglob("*.smali")}
    transform(tree)
    dex = work / "classes.dex"
    subprocess.run([JAVA, "-Xmx800m", "-jar", SMALI / "smali.jar",
                    "a", "-a", "35", "-j", "3", tree, "-o", dex], check=True)
    readback = work / "readback"
    disassemble(dex, readback)
    after = {p.relative_to(readback): smali_digest(p) for p in readback.rglob("*.smali")}
    assert before.keys() <= after.keys()
    assert {str(p) for p in after.keys() - before.keys()} == added
    assert {str(p) for p in before if before[p] != after[p]} == changed

    with ZipFile(source) as original:
        replacements = {dex_entry: dex.read_bytes()}
        if manifest_patch is not None:
            replacements["AndroidManifest.xml"] = manifest_patch(original.read("AndroidManifest.xml"))
        candidate = artifacts / source.name
        with ZipFile(candidate, "x") as target:
            for info in original.infolist():
                if not SIGNATURE.fullmatch(info.filename):
                    data = replacements.get(info.filename)
                    target.writestr(copy(info), original.read(info) if data is None else data)
        with ZipFile(candidate) as target:
            names = {n for n in original.namelist() if not SIGNATURE.fullmatch(n)}
            assert names == set(target.namelist())
            assert all(original.read(n) == target.read(n) for n in names - replacements.keys())
            assert all(target.read(n) == data for n, data in replacements.items())
    print(digest(candidate), candidate, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--systemui", action="store_true", help="patch only the SystemUI boot fix")
    scope.add_argument("--keyguard-chrome", action="store_true",
                       help="patch the top and bottom bars on the shortcut candidate")
    scope.add_argument("--boot-followup", action="store_true",
                       help="patch the SystemUI and Keyguard from OTA 1795884126")
    scope.add_argument("--keyguard-stock-geometry", type=Path, metavar="BASE_APK",
                       help="apply the runtime fixes to the fixed-height 1795884126 Keyguard")
    scope.add_argument("--statusbar-and-shortcut", action="store_true",
                       help="patch status bar startup and fixed-height Keyguard shortcut teardown")
    scope.add_argument("--bluetooth-audio-start", action="store_true",
                       help="declare the modern Bluetooth permission and handle denied audio queries")
    scope.add_argument("--window-insets-and-recents", action="store_true",
                       help="respect the real top inset and adapt the recent-apps close request")
    scope.add_argument("--inset-and-activity-adapters", action="store_true",
                       help="use insets below the lockscreen and adapt SystemUI activity entry points")
    scope.add_argument("--recents-blur-library", action="store_true",
                       help="reuse the compatible R1 blur library from the paired Keyguard")
    scope.add_argument("--recents-icon-blur", action="store_true",
                       help="adapt the recent-task icon outline to Android's current BlurMaskFilter")
    scope.add_argument("--keyguard-status-bar-mode", action="store_true",
                       help="apply the R1 classic or adaptive lockscreen status bar appearance")
    scope.add_argument("--keyguard-quick-item-insets", action="store_true",
                       help="measure the OEM shortcut editor against the current status bar")
    scope.add_argument("--keyguard-toast-window", action="store_true",
                       help="attach OEM Toast windows to their current Android 15 owner")
    scope.add_argument("--recorder-consent-identity", type=Path, nargs="?", metavar="BASE_APK",
                       const=DEVICE / "recorder-darwin/R1DarwinScreenRecorder.apk",
                       help="explicitly share caller identity with the system capture consent activity")
    scope.add_argument("--recorder-saved-notification", type=Path, metavar="BASE_APK",
                       help="open the captured video from the original saved notification")
    scope.add_argument("--keyguard-emergency-resources", action="store_true",
                       help="use current framework emergency-call and SIM configuration symbols")
    scope.add_argument("--keyguard-emergency-label", action="store_true",
                       help="resolve the original emergency-call label on the current framework")
    scope.add_argument("--keyguard-emergency-button-refresh", action="store_true",
                       help="resolve the shared emergency button text and icon during refresh")
    scope.add_argument("--keyguard-pin-key-shadow", action="store_true",
                       help="use the original PIN artwork without Android button shadow")
    scope.add_argument("--toast-shade-recents-gallery", action="store_true",
                       help="patch SystemUI toast, ordinary shade, Recents and the local Gallery startup")
    scope.add_argument("--panel-bottom-insets", action="store_true",
                       help="keep notification tabs and the Recents clear button above navigation")
    scope.add_argument("--restore-shade-handle-layout", action="store_true",
                       help="restore OEM handle placement for the paired window-layer fix")
    scope.add_argument("--repair-shade-inflate", type=Path, metavar="BASE_APK",
                       help="correct the shade inflation register in the combined panel candidate")
    scope.add_argument("--gallery-accessibility", action="store_true",
                       help="keep Gallery virtual nodes via the current AOSP accessibility helper")
    scope.add_argument("--qs-startup", action="store_true",
                       help="adapt the remaining default tiles with mixed broadcast filters")
    scope.add_argument("--systemui-shell-command", action="store_true",
                       help="close unsupported SystemUI shell command pipes without crashing")
    scope.add_argument("--screenshot-tile-listener", type=Path, nargs="?", metavar="BASE_APK",
                       const=DEVICE / "stock-systemui/first-matched/SystemUI-Matched.apk",
                       help="run the OEM screenshot tile EventBus registration on the UI handler")
    scope.add_argument("--gallery-force-touch", action="store_true",
                       help="adapt the OEM Gallery force-touch test to Android display APIs")
    scope.add_argument("--gallery-local-tracker", action="store_true",
                       help="satisfy the OEM telemetry ABI without collecting local Gallery data")
    scope.add_argument("--gallery-status-tap", action="store_true",
                       help="connect the Gallery GL grid to the focused-window status-bar callback")
    scope.add_argument("--gallery-local-permissions", action="store_true",
                       help="use the OEM local path with Android 15 media permissions")
    scope.add_argument("--gallery-local-interaction", action="store_true",
                       help="adapt Gallery gestures and navigation insets and disable cloud UI")
    scope.add_argument("--gallery-context-menu", action="store_true",
                       help="show OEM Gallery actions through the Android context menu")
    args = parser.parse_args()
    artifacts = Path(os.environ["R1_BUILD_ARTIFACTS"])
    output = Path(os.environ["R1_BUILD_OUTPUT"])
    keyguard_base_sha = "f33bef67272408685a0867aef18bdf0f84d51ca0afeadc716e09858b55dffdcb"
    keyguard_runtime_classes = {"com/smartisanos/keyguard/KeyguardHostView.smali",
                                "com/smartisanos/utils/Utils.smali"}
    if args.screenshot_tile_listener:
        prepare(args.screenshot_tile_listener,
                "a94dc511a464f0b2555c4251db8efabfce93204d2b0e9f0c64e4399d501af575",
                screenshot_tile_listener, {SCREENSHOT_TILE}, artifacts, output,
                added={SCREENSHOT_LISTENING})
    elif args.systemui_shell_command:
        prepare(DEVICE / "stock-systemui/first-matched/SystemUI-Matched.apk",
                "8dbbb9b33d5bd85d8e62d8fef30bfa0729455cfaed4c4831710edbabcaf1603e",
                systemui_shell_command, {COMMAND_QUEUE}, artifacts, output)
    elif args.gallery_context_menu:
        prepare(DEVICE / "stock-systemui/first-matched/GallerySmartisan-Local-Test.apk",
                "c0ba3458fd1d37bf4caa7249bd9765a1fa6adb384b3984918bda423e18b6c187",
                gallery_context_menu, {GALLERY_CONTEXT_MENU, GALLERY_INPUT},
                artifacts, output)
    elif args.gallery_local_interaction:
        prepare(DEVICE / "stock-systemui/first-matched/GallerySmartisan-Local-Test.apk",
                "92765b65111eed7ba5ab7efa03d3f4064697ee75c0ab76a5c56b8fd3b8298bc3",
                gallery_local_interaction,
                {GALLERY_INPUT, GALLERY_MEDIA_SET, GALLERY_CLOUD_OBSERVER, GALLERY_PHONE},
                artifacts, output, added={GALLERY_NAV_INSETS})
    elif args.gallery_local_permissions:
        prepare(DEVICE / "stock-systemui/first-matched/GallerySmartisan-Local-Test.apk",
                "30034c0466ce82dad14d24bc0d85279f2f1c8b1003f35f957ab21d033652df50",
                gallery_local_permissions, {GALLERY_PHONE, GALLERY_PERMISSIONS},
                artifacts, output)
    elif args.gallery_status_tap:
        prepare(DEVICE / "stock-systemui/first-matched/GallerySmartisan-Local-Test.apk",
                "dd425e8b91320a3b018ef267ac8d0f1fd65efcc46fdc7c7e613c9edc6e8f8478",
                gallery_status_tap, {GALLERY_STATUS_TAP, GALLERY_GL_ROOT}, artifacts, output,
                added={GALLERY_INTENT})
    elif args.gallery_local_tracker:
        prepare(DEVICE / "stock-systemui/first-matched/GallerySmartisan-Local-Test.apk",
                "9e36d49b3a99ad7c5f6cfd0a23e126026a66ba1d7d43278f4aaf6c53a1734cb6",
                gallery_local_tracker, {GALLERY_ACTIVITY}, artifacts, output,
                added={GALLERY_TRACKER})
    elif args.gallery_force_touch:
        prepare(DEVICE / "stock-systemui/first-matched/GallerySmartisan-Local-Test.apk",
                "47dc3e0847775960d13d9de4a5148b875bf6a6389e6376709b87721d4b5315d9",
                gallery_force_touch, {GALLERY_FORCE_TOUCH}, artifacts, output)
    elif args.gallery_accessibility:
        prepare(DEVICE / "stock-systemui/first-matched/GallerySmartisan-Local-Test.apk",
                "66b8daf28ab23ccc92f156113703690d6993d45298c079e1beeb8e28daa7fbd6",
                gallery_accessibility, {"com/smartisan/gallery/app/Q.smali"},
                artifacts, output, added=GALLERY_ACCESSIBILITY_CLASSES)
    elif args.repair_shade_inflate:
        prepare(args.repair_shade_inflate,
                "ac981397ffa5dfdc78a309869ec4352afd5a93dff59f2e95c04550b2e5c860a7",
                fix_shade_inflate_registers,
                {"com/android/systemui/statusbar/phone/NotificationPanelView.smali",
                 "com/android/systemui/recents/misc/SystemServicesProxy.smali"},
                artifacts, output)
    elif args.restore_shade_handle_layout:
        prepare(DEVICE / "stock-systemui/first-matched/SystemUI-Matched.apk",
                "b9a01b90d7323ea13863c54972b9d24576bebb5e4b939e7240e8d9192886c1b8",
                restore_shade_handle_layout,
                {"com/android/systemui/statusbar/phone/CloseDragHandle.smali"},
                artifacts, output)
    elif args.panel_bottom_insets:
        prepare(DEVICE / "stock-systemui/first-matched/SystemUI-Matched.apk",
                "e55e0c2c1400c9a618f240b744ef4410f9da1c18766534234492168b6ec9a9c8",
                panel_bottom_insets, {"com/android/systemui/recents/views/RecentsView.smali",
                                      "com/android/systemui/statusbar/phone/CloseDragHandle.smali"},
                artifacts, output)
    elif args.toast_shade_recents_gallery:
        paired = DEVICE / "stock-systemui/first-matched"
        prepare(paired / "SystemUI-Matched.apk",
                "307c5eec88ecb0361aaf7c537187610832d9219c093c152707c802daa3c24bbe",
                systemui_toast_shade_recents, {"com/android/systemui/" + path for path in (
                    "statusbar/r1toast/OriginalArtwork.smali",
                    "statusbar/phone/NotificationPanelView.smali",
                    "util/ActivityManagerProxy.smali")},
                artifacts, output,
                manifest_patch=lambda manifest: declare_systemui_permission(
                    manifest, "android.permission.QUERY_ALL_PACKAGES"))
        prepare(paired / "GallerySmartisan-Local-Test.apk",
                "90537a74a31903660cef2588f986648008d880601225b5be961de992ae7d4a45",
                gallery_local_start, {"com/android/gallery3d/app/GalleryAppImpl.smali"},
                artifacts, output)
    elif args.keyguard_emergency_resources:
        prepare(DEVICE / "stock-systemui/first-matched/KeyguardSmartisan-Matched.apk",
                "36c91b2b8e453e5b00f863292175ec8a9f71ef26ec315264c9fdedc2aea46b75",
                keyguard_emergency_resources,
                {"com/smartisanos/utils/KeyguardLockPatternUtils.smali"}, artifacts, output)
    elif args.keyguard_emergency_label:
        prepare(DEVICE / "stock-systemui/first-matched/KeyguardSmartisan-Matched.apk",
                "42192ce834e64e93cab7a49a3bc9ba4129e302892b69cbc8af668f813d0136b1",
                keyguard_emergency_label,
                {f"com/smartisanos/keyguard/{view}.smali"
                 for view in KEYGUARD_EMERGENCY_LABEL_VIEWS}, artifacts, output)
    elif args.keyguard_emergency_button_refresh:
        prepare(DEVICE / "stock-systemui/first-matched/KeyguardSmartisan-Matched.apk",
                "3f3c85dd20bbdd0eed302b3cc1b2fd0ee748ebf4da7c19b355a197bd0e23b0fa",
                keyguard_emergency_button_refresh,
                {"com/smartisanos/utils/KeyguardLockPatternUtils.smali"}, artifacts, output)
    elif args.keyguard_pin_key_shadow:
        prepare(DEVICE / "stock-systemui/first-matched/KeyguardSmartisan-Matched.apk",
                "ee160db0590fae7bdcf032c1933c6e1272dfce9c61e11b7b6789ad69b0499d28",
                keyguard_pin_key_shadow,
                {"com/smartisanos/keyguard/KeyguardPINView.smali"}, artifacts, output)
    elif args.keyguard_quick_item_insets:
        prepare(DEVICE / "stock-systemui/first-matched/KeyguardSmartisan-Matched.apk",
                "152059b8fc5b6a2671ec7b68e2cbeeb89f0ce4651f7981f82890afb80b0be51a",
                keyguard_quick_item_insets,
                {"com/smartisanos/keyguard/QuickItemSettingActivity.smali"},
                artifacts, output)
    elif args.keyguard_toast_window:
        prepare(DEVICE / "stock-systemui/first-matched/KeyguardSmartisan-Matched.apk",
                "c78dfe9f4f68bb44cd3c459e31dec6dfc428cba9f510076783b334834f3d85a0",
                keyguard_toast_window, KEYGUARD_TOAST_FILES, artifacts, output,
                added={KEYGUARD_TOAST_WINDOW[1:-1] + ".smali",
                       KEYGUARD_TOAST_WINDOW[1:-1] + "$$ExternalSyntheticLambda0.smali"})
    elif args.recorder_consent_identity:
        prepare(args.recorder_consent_identity,
                "fad37bb998c5ff22d010dbba15ec8ac8817e674e7ad66ba4336298ee6e43b760",
                recorder_consent_identity, {f"{RECORDER_CONSENT}.smali"}, artifacts, output)
    elif args.recorder_saved_notification:
        prepare(args.recorder_saved_notification,
                "8743754ee00489b05368a7455e2371aea5cfb52c19758052746d1387305fa7ba",
                recorder_saved_notice, RECORDER_SAVED_NOTICE_FILES, artifacts, output,
                manifest_patch=lambda manifest: declare_systemui_permission(
                    manifest, "android.permission.POST_NOTIFICATIONS",
                    anchor="android.permission.SYSTEM_ALERT_WINDOW"))
    elif args.keyguard_status_bar_mode:
        prepare(DEVICE / "stock-systemui/first-matched/KeyguardSmartisan-Matched.apk",
                "512563bc679d9613db79e203cf4debde8e14a5ba22b0746fa02b495b8ace59d8",
                keyguard_status_bar_mode, {"com/smartisanos/keyguard/KeyguardHostView.smali",
                                           "com/smartisanos/keyguard/KeyguardHostView$22.smali"},
                artifacts, output)
    elif args.recents_icon_blur:
        prepare(DEVICE / "stock-systemui/first-matched/SystemUI-Matched.apk",
                "d772341ee508f1b4022facc5079e6ba03600e5cdf50787fab9e86d90d8d18832",
                recents_icon_blur, {"com/android/systemui/recents/views/HolographicOutlineHelper.smali"},
                artifacts, output)
    elif args.recents_blur_library:
        paired = DEVICE / "stock-systemui/first-matched"
        add_recents_blur_library(paired / "SystemUI-Matched.apk",
                                 paired / "KeyguardSmartisan-Matched.apk", artifacts)
    elif args.inset_and_activity_adapters:
        paired = DEVICE / "stock-systemui/first-matched"
        prepare(paired / "SystemUI-Matched.apk",
                "45ae93dc574b901409553884cdcf430122bd3f826aa33684f2ddfb3ff838080a",
                systemui_activity_adapters, {"com/android/systemui/util/ActivityManagerProxy.smali",
                                            "com/android/systemui/recents/RecentsActivity.smali"},
                artifacts, output,
                manifest_patch=lambda manifest: declare_systemui_permission(
                    manifest, "android.permission.READ_WALLPAPER_INTERNAL"))
        prepare(paired / "KeyguardSmartisan-Matched.apk",
                "a39ed1b5ffd918b4dde64bd191f200ed9fe3aa44b1afde99032322b784d5c970",
                window_insets_ignore_z_order, {"com/smartisanos/keyguard/R1KeyguardWindowContext.smali"},
                artifacts, output)
    elif args.window_insets_and_recents:
        paired = DEVICE / "stock-systemui/first-matched"
        prepare(paired / "SystemUI-Matched.apk",
                "bddc8e5109983753dd5217bf8c31791da2480d869d5be7e72ca463f0b964a145",
                close_recents_dialogs, {"com/android/systemui/recents/misc/SystemServicesProxy.smali"},
                artifacts, output,
                manifest_patch=lambda manifest: declare_systemui_permission(
                    manifest, "android.permission.BROADCAST_CLOSE_SYSTEM_DIALOGS"))
        prepare(paired / "KeyguardSmartisan-Matched.apk",
                "d01628fb6ce1053fb1764cf5339d0e59462d92117490553b546d01edcaa3ac51",
                keyguard_status_inset, {"com/smartisanos/keyguard/R1KeyguardWindowContext.smali"},
                artifacts, output)
    elif args.bluetooth_audio_start:
        prepare(DEVICE / "stock-systemui/first-matched/SystemUI-Matched.apk",
                "47588409b5fe8ed94d8a65ecfbe3c3125db69d7a6f2b32e881bee75ad9df8e29",
                bluetooth_audio_start,
                {"com/android/systemui/statusbar/phone/PhoneStatusBarPolicy$HeadsetServiceListener.smali"},
                artifacts, output,
                manifest_patch=lambda manifest: declare_systemui_permission(
                    manifest, "android.permission.BLUETOOTH_CONNECT"))
    elif args.statusbar_and_shortcut:
        paired = DEVICE / "stock-systemui/first-matched"
        prepare(paired / "SystemUI-Matched.apk",
                "cb3df0805639d6920287f1ab82e5a0dd1d270d0824987f6a66d2bb788d218b77",
                status_bar_start, {"com/android/systemui/statusbar/BaseStatusBar.smali"},
                artifacts, output)
        prepare(paired / "KeyguardSmartisan-Matched.apk",
                "1f2345898ad83013876d3b282b6f0f8deee5a0bc1580118a95abfefdfbb69ef1",
                keyguard_shortcut_finish, {"com/smartisanos/keyguard/KeyguardHostView.smali"},
                artifacts, output)
    elif args.keyguard_stock_geometry:
        prepare(args.keyguard_stock_geometry, keyguard_base_sha, keyguard_runtime,
                keyguard_runtime_classes, artifacts, output)
    elif args.qs_startup:
        prepare(DEVICE / "stock-systemui/first-matched/SystemUI-Matched.apk",
                "081a6c5ed592c5fe1ea0e846620cad82d28f0d383efbd8c4b9cdb3aeb7bb1e64",
                remaining_qs_receivers,
                {f"com/android/systemui/qs/tiles/{tile}.smali" for tile in LOCAL_QS_RECEIVERS},
                artifacts, output)
    elif args.boot_followup:
        paired = DEVICE / "stock-systemui/first-matched"
        prepare(paired / "SystemUI-Matched.apk",
                "304c1877a1a20f80568ed9750e9b86146b67f02baa7bc8da0d4c6a440807b2db",
                mobile_data_receiver, {"com/android/systemui/qs/tiles/MobileDataTile.smali"},
                artifacts, output)
        prepare(paired / "KeyguardSmartisan-Matched.apk", keyguard_base_sha, keyguard_runtime,
                keyguard_runtime_classes, artifacts, output)
    elif args.systemui:
        prepare(DEVICE / "stock-systemui/first-matched/SystemUI-Matched.apk",
                "286c17410ff8dd7677739ed9e8776a8fe144a96d80b1c7a3b6a4d66ecb5af750",
                systemui, {"statusbar/policy/PreventMistakenlyTouchHelper.smali"},
                artifacts, output)
    elif args.keyguard_chrome:
        package = "com/smartisanos/keyguard/"
        prepare(DEVICE / "stock-systemui/first-matched/KeyguardSmartisan-Matched.apk",
                "f93f93135f1deade09152e2d5fef7b55908575d9eb6280aa9228e56def917939",
                keyguard_chrome, {package + name for name in (
                    "KeyguardViewManager.smali", "KeyguardViewManager$ViewManagerHost.smali",
                    "KeyguardHostView.smali", "widgets/KeyguardViewPager.smali")},
                artifacts, output)
    else:
        prepare(DEVICE / "stock-systemui/first-matched/KeyguardSmartisan-Matched.apk",
                "a04882215506ef29a0e6414173c9fe02b8ba05e2c39b81e08e1a9828b8ee8b26",
                keyguard, {"com/smartisanos/keyguard/KeyguardActivityLauncher.smali",
                           "com/smartisanos/keyguard/widgets/SwitchExTorch.smali"}, artifacts, output)
        prepare(DEVICE / "weather/SmartisanWeatherRevived.apk",
                "46347c3d2950a6ebb4c7b60496d24da6a1814b9762dd7f18b3fbb272d8f601ae",
                weather, {"b1.smali"}, artifacts, output)
