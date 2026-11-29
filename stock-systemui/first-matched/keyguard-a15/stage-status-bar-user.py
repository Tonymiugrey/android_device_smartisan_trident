"""Refresh the current user's status-bar style while Keyguard remains attached."""

import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from port_r2_gallery import canonical_smali_digest
from port_shortcuts_location import edit, prepare, replace_once

source = Path(sys.argv[1])
expected = "3a869b082ea8d01084e715b01515708fa74117b4bc6b80534d3e89a152630868"
package = "com/smartisanos/keyguard"
view_path = f"{package}/KeyguardHostView.smali"
callback_path = f"{package}/R1StatusBarUserRefresh.smali"
view = f"L{package}/KeyguardHostView;"
monitor = f"L{package}/KeyguardUpdateMonitor;"
monitor_callback = f"L{package}/KeyguardUpdateMonitorCallback;"
callback = f"L{package}/R1StatusBarUserRefresh;"
field = f"{view}->mR1StatusBarUserRefresh:{callback}"
resolver = "Landroid/content/ContentResolver;"
observe_signature = "(Landroid/net/Uri;ZLandroid/database/ContentObserver;"


def wire(tree):
    target = tree / view_path
    anchor = ".field private mR1SystemStatusBarVisible:Z"
    target.write_text(replace_once(target.read_text(), anchor,
                                   anchor + f"\n\n.field private mR1StatusBarUserRefresh:{callback}"))

    observer = (
        '    const-string v4, "3rd_app_status_bar_mode"\n\n'
        "    invoke-static {v4}, Landroid/provider/Settings$System;->getUriFor(Ljava/lang/String;)Landroid/net/Uri;\n\n"
        "    move-result-object v4\n\n")
    old = (observer + f"    invoke-virtual {{v1, v4, v3, v5}}, {resolver}"
                      f"->registerContentObserver{observe_signature})V")
    new = (observer + f"    invoke-static {{v1, v4, v3, v5}}, {callback}"
                      f"->observe({resolver}{observe_signature[1:]})V")
    edit(target, "<init>(Landroid/content/Context;Landroid/util/AttributeSet;)V",
         lambda code: replace_once(code, old, new))

    base = f"L{package}/KeyguardViewBase;"
    attach = f"    invoke-super {{p0}}, {base}->onAttachedToWindow()V"
    edit(target, "onAttachedToWindow()V", lambda code: replace_once(code, attach, attach + f"""

    new-instance v0, {callback}
    invoke-direct {{v0, p0}}, {callback}-><init>({view})V
    iput-object v0, p0, {field}
    iget-object v1, p0, {view}->mContext:Landroid/content/Context;
    invoke-static {{v1}}, {monitor}->getInstance(Landroid/content/Context;){monitor}
    move-result-object v1
    invoke-virtual {{v1, v0}}, {monitor}->registerCallback({monitor_callback})V"""))

    detach = f"    invoke-super {{p0}}, {base}->onDetachedFromWindow()V"
    edit(target, "onDetachedFromWindow()V", lambda code: replace_once(
        code, ".registers 2", ".registers 3"))
    edit(target, "onDetachedFromWindow()V", lambda code: replace_once(code, detach, f"""    iget-object v0, p0, {field}
    if-eqz v0, :r1_user_callback_removed
    iget-object v1, p0, {view}->mContext:Landroid/content/Context;
    invoke-static {{v1}}, {monitor}->getInstance(Landroid/content/Context;){monitor}
    move-result-object v1
    invoke-virtual {{v1, v0}}, {monitor}->removeCallback({monitor_callback})V
    const/4 v0, 0x0
    iput-object v0, p0, {field}

    :r1_user_callback_removed
{detach}"""))

    (tree / callback_path).write_text(f""".class final {callback}
.super {monitor_callback}

.field private final host:{view}

.method constructor <init>({view})V
    .registers 2
    invoke-direct {{p0}}, {monitor_callback}-><init>()V
    iput-object p1, p0, {callback}->host:{view}
    return-void
.end method

.method static observe({resolver}{observe_signature[1:]})V
    .registers 5
    const/4 v0, -0x1
    invoke-virtual {{p0, p1, p2, p3, v0}}, {resolver}->registerContentObserver{observe_signature}I)V
    return-void
.end method

.method onUserSwitchComplete(I)V
    .registers 3
    iget-object v0, p0, {callback}->host:{view}
    invoke-virtual {{v0}}, {view}->refreshR1StatusBarMode()V
    return-void
.end method
""")


prepare(source, expected, wire, {view_path}, Path(os.environ["R1_BUILD_ARTIFACTS"]),
        Path(os.environ["R1_BUILD_OUTPUT"]), added={callback_path},
        smali_digest=canonical_smali_digest)
