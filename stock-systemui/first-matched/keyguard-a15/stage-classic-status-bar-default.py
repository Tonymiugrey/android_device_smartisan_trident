"""Use the stock classic header mode before SystemUI publishes its insets."""

import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from port_r2_gallery import canonical_smali_digest
from port_shortcuts_location import edit, prepare, replace_once


source = Path(sys.argv[1])
expected = "7f9ab07cb2acddd8faee51f47c6c4ab542e97e17af61f13bdf692891f8ce8502"
path = "com/smartisanos/keyguard/KeyguardHostView.smali"
host = "Lcom/smartisanos/keyguard/KeyguardHostView;"
visible = f"{host}->mR1SystemStatusBarVisible:Z"


def patch(tree):
    target = tree / path
    edit(target, "refreshR1StatusBarMode()V", lambda body: replace_once(body, f"""
    iget-boolean v4, p0, {visible}

    if-eqz v4, :cond_1d
""", ""))

    def remove_status_inset_observer(body):
        start = body.index("    invoke-static {}, Landroid/view/WindowInsets$Type;->statusBars()I")
        end = body.index("    invoke-static {p1}, Lcom/smartisanos/keyguard/R1BottomNavGeometry;", start)
        assert visible in body[start:end] and "->refreshR1StatusBarMode()V" in body[start:end]
        return body[:start] + body[end:]

    edit(target, "onApplyWindowInsets(Landroid/view/WindowInsets;)Landroid/view/WindowInsets;",
         remove_status_inset_observer)
    edit(target, "onDetachedFromWindow()V", lambda body: replace_once(body, f"""
    const/4 v0, 0x0

    iput-boolean v0, p0, {visible}
""", ""))
    text = replace_once(target.read_text(), ".field private mR1SystemStatusBarVisible:Z\n\n", "")
    assert visible not in text
    target.write_text(text)


prepare(source, expected, patch, {path}, Path(os.environ["R1_BUILD_ARTIFACTS"]),
        Path(os.environ["R1_BUILD_OUTPUT"]), smali_digest=canonical_smali_digest)
