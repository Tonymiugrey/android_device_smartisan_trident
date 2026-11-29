"""Keep the stock Keyguard wallpaper header when there is no real status bar."""

import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from port_r2_gallery import canonical_smali_digest
from port_shortcuts_location import edit, prepare, replace_once


source = Path(sys.argv[1])
expected = "f0b13e22f70578e06ab896b9ce4928d8b43344105f7b064d8c8fdbbff03d97e9"
path = "com/smartisanos/keyguard/KeyguardHostView.smali"
host = "Lcom/smartisanos/keyguard/KeyguardHostView;"
status_visible = f"{host}->mR1SystemStatusBarVisible:Z"
pager = "Lcom/smartisanos/keyguard/widgets/KeyguardViewPager;"


def patch(tree):
    target = tree / path
    field = ".field private mR1ClassicStatusBar:Z"
    target.write_text(replace_once(target.read_text(), field, field
                                   + "\n\n.field private mR1SystemStatusBarVisible:Z"))

    def observe(insets):
        anchor = "    invoke-static {p1}, Lcom/smartisanos/keyguard/R1BottomNavGeometry;->bottomInset(Landroid/view/WindowInsets;)I"
        return replace_once(insets, anchor, f"""    invoke-static {{}}, Landroid/view/WindowInsets$Type;->statusBars()I
    move-result v0
    invoke-virtual {{p1, v0}}, Landroid/view/WindowInsets;->isVisible(I)Z
    move-result v0
    iget-boolean v1, p0, {status_visible}
    if-eq v0, v1, :r1_status_unchanged
    iput-boolean v0, p0, {status_visible}
    invoke-virtual {{p0}}, {host}->refreshR1StatusBarMode()V

    :r1_status_unchanged
{anchor}""")

    edit(target, "onApplyWindowInsets(Landroid/view/WindowInsets;)Landroid/view/WindowInsets;",
         observe)

    def respect_owner(method):
        condition = "    if-eq v1, v2, :cond_19"
        method = replace_once(method, condition, condition + f"""
    iget-boolean v4, p0, {status_visible}
    if-eqz v4, :cond_19
""")
        set_visibility = f"    invoke-virtual {{v0, v1}}, {pager}->setVisibility(I)V"
        return replace_once(method, set_visibility, f"""    invoke-virtual {{v0}}, {pager}->getVisibility()I
    move-result v4
    if-eq v4, v1, :cond_22
{set_visibility}
    if-nez v1, :r1_header_changed
    invoke-direct {{p0}}, {host}->updateWallpaperStatus()V
    :r1_header_changed""")

    edit(target, "refreshR1StatusBarMode()V", respect_owner)
    teardown = f"    invoke-super {{p0}}, Lcom/smartisanos/keyguard/KeyguardViewBase;->onDetachedFromWindow()V"
    edit(target, "onDetachedFromWindow()V", lambda code: replace_once(code, teardown, f"""    const/4 v0, 0x0
    iput-boolean v0, p0, {status_visible}
{teardown}"""))


prepare(source, expected, patch, {path}, Path(os.environ["R1_BUILD_ARTIFACTS"]),
        Path(os.environ["R1_BUILD_OUTPUT"]), smali_digest=canonical_smali_digest)
