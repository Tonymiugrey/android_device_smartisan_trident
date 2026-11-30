#!/usr/bin/env python3
"""Compose R1's held crop frontend with the existing scoped long-capture service."""

import argparse
from hashlib import sha256
from pathlib import Path


EXPECTED = (
    "14f6534d4f4907071d4e4fa41eeef121a73955f1803ce8ad5a993b0bf317a095",
    "b0784d3963eb219c994ce15cc6f8236b5b4536b727a26b04178fff0da777cdad",
    "9aa47285ceec26f3e2c54159e0e87da6d5cc1ee1c79040b90eaaf3efacadf37e",
    "6bffbc92a5389411191822d48b760a779c157b4f899ac8b13cfa46b6085e9ee4",
)

CHROME = """
    # Focusable preview suspends the exact native lease until its original source regains focus.
    const/16 v2, 0x7d8

    if-ne p5, v2, :r1_finish_crop_flags

    const-string v2, "R1HeldScreenshotMenu"

    invoke-virtual {v0, v2}, Landroid/view/WindowManager$LayoutParams;->setTitle(Ljava/lang/CharSequence;)V

    :r1_finish_crop_flags
"""

SCROLL_BUTTON = """
        final View scrollButton = view.findViewById(0x7f120113); // Stock scroll button.
        if (scroll != null && scrollButton != null) {
            scrollButton.setVisibility(View.VISIBLE);
            scrollButton.setEnabled(false);
            scroll.whenReady(() -> {
                if (activeUi == ui) scrollButton.setEnabled(scroll.hasSupportedTarget());
            });
            scrollButton.setOnClickListener(ignored -> {
                if (!scroll.hasSupportedTarget() || !gate.confirm()) return;
                view.setVisibility(View.INVISIBLE);
                try {
                    scroll.start();
                } catch (RuntimeException | LinkageError e) {
                    s.cancel();
                }
            });
        }
"""


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("Reviewed held scroll anchor no longer matches")
    return source.replace(old, new, 1)


def change_window(controller):
    begin = controller.index(".method r1OpenCrop(")
    end = controller.index(".end method", begin)
    method = controller[begin:end]
    method = replace_once(method, "Ljava/lang/Runnable;Z)V\n    .registers 8",
                          "Ljava/lang/Runnable;ZI)V\n    .registers 9")
    method = replace_once(method, "    const/16 v1, 0x7f4\n\n    iput v1, v0, ",
                          "    iput p5, v0, ")
    flags = "    or-int/lit16 v1, v1, 0x2000\n"
    method = replace_once(method, flags, flags + "    and-int/lit8 v1, v1, -0x9\n" + CHROME)
    return controller[:begin] + method + controller[end:]


def change_bridge(bridge):
    begin = bridge.index(".method public static open(")
    end = bridge.index(".end method", begin)
    method = bridge[begin:end].replace("Ljava/lang/Runnable;Z)V", "Ljava/lang/Runnable;ZI)V")
    method = replace_once(method, "    .registers 5", "    .registers 6")
    method = replace_once(method, "invoke-virtual {p0, p1, p2, p3, p4}",
                          "invoke-virtual/range {p0 .. p5}")
    return bridge[:begin] + method + bridge[end:]


def change_frontend(frontend):
    frontend = replace_once(frontend, "    private SosCropConfirm guard;",
                            "    private SosCropConfirm guard;\n"
                            "    private SosHeldScroll activeScroll;")
    frontend = replace_once(frontend, """        final Context wc = owner.createDisplayContext(d)
                .createWindowContext(WindowManager.LayoutParams.TYPE_SCREENSHOT, null);""", """        final SosHeldScroll scroll = SosHeldScroll.prepare(s, d);
        activeScroll = scroll;
        final int windowType = scroll == null ? WindowManager.LayoutParams.TYPE_SCREENSHOT
                : WindowManager.LayoutParams.TYPE_SYSTEM_DIALOG;
        final Context wc = scroll == null ? owner.createDisplayContext(d)
                .createWindowContext(windowType, null) : scroll.chromeContext();""")
    frontend = replace_once(frontend, "                Runnable.class, boolean.class)"
                            ".invoke(null, ui, s, confirm, cancel, nav);",
                            "                Runnable.class, boolean.class, int.class)"
                            ".invoke(null, ui, s, confirm, cancel, nav, windowType);" + SCROLL_BUTTON)
    return replace_once(frontend, "        activeUi = null;",
                        "        activeUi = null;\n"
                        "        if (activeScroll != null) activeScroll.close();\n"
                        "        activeScroll = null;")


def guard_scroll_publication(session):
    signature = "  public void saveFinal(Bitmap image){saveFinal(image,u->{});}\n"
    session = replace_once(session, signature, """  boolean mayUseEditor() {
    return mayShowInteractive() && hasProof();
  }
""" + signature)
    signature = "  public void saveFinal(Bitmap image,Consumer<Uri> result){\n"
    session = replace_once(session, signature, signature + """    saveFinal(image, () -> true, result);
  }
  void saveFinal(Bitmap image, java.util.function.BooleanSupplier sourceValid,
                 Consumer<Uri> result) {
""")
    for error in ("expired", "expired before publish"):
        check = f'if(!mayShowInteractive() || !hasProof())throw new IOException("{error}");'
        session = replace_once(session, check,
                               check.replace("!hasProof()", "!hasProof() || !sourceValid.getAsBoolean()"))
    return session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("controller", type=Path, help="GlobalScreenshot.smali from port_shell")
    parser.add_argument("bridge", type=Path, help="Reviewed R1CropSurface.smali")
    parser.add_argument("frontend", type=Path, help="SosCropFrontend.java from port_doodle")
    parser.add_argument("session", type=Path, help="Reviewed SosCaptureSession.java")
    parser.add_argument("output", type=Path, help="New directory for the review source set")
    args = parser.parse_args()
    inputs = [path.read_bytes() for path in (args.controller, args.bridge, args.frontend, args.session)]
    if tuple(sha256(contents).hexdigest() for contents in inputs) != EXPECTED:
        parser.error("Held screenshot input changed; review the exact source before merging")
    output = {
        "GlobalScreenshot.smali": change_window(inputs[0].decode()),
        "R1CropSurface.smali": change_bridge(inputs[1].decode()),
        "SosCropFrontend.java": change_frontend(inputs[2].decode()),
        "SosCaptureSession.java": guard_scroll_publication(inputs[3].decode()),
        "SosHeldScroll.java": Path(__file__).with_name("SosHeldScroll.java").read_text(),
        "SosHeldEditor.java": Path(__file__).with_name("SosHeldEditor.java").read_text(),
    }
    args.output.mkdir()
    for name, contents in output.items():
        (args.output / name).write_text(contents)


if __name__ == "__main__":
    main()
