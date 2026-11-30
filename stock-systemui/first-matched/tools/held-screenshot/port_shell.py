#!/usr/bin/env python3
"""Expose stock frame selection only in the reviewed, owner-bound crop frontend."""

import argparse
from hashlib import sha256
from pathlib import Path
import re


REVIEWED_CROP = "a738ee5f902289dae55d0682d7986f30fb20e379925c592bb4b18daa4006b3bb"
GLOBAL = "Lcom/android/systemui/screenshot/GlobalScreenshot;"
BUTTON = "Landroid/widget/Button;"
CROP_FRONTEND = "Lcom/android/systemui/screenshot/r1port/SosCropFrontend;"

HIDE_STOCK_SHELL = (
    f"    iget-object v0, p0, {GLOBAL}->mShellScreenshotButton:{BUTTON}\n\n"
    f"    invoke-static {{v0}}, {CROP_FRONTEND}->hide({BUTTON})V\n\n"
)
FRAME_SIZE = f"""
    iget-object v2, p0, {GLOBAL}->mShellScreenshotButton:{BUTTON}

    invoke-virtual {{v2}}, {BUTTON}->isActivated()Z

    move-result v2

    if-eqz v2, :r1_validate_crop_size

    iget v3, p0, {GLOBAL}->mShellWidth:I

    iget v4, p0, {GLOBAL}->mShellHeight:I

    goto :r1_validate_output_size

    :r1_validate_crop_size
    invoke-virtual {{v1}}, Landroid/graphics/Rect;->width()I

    move-result v3

    invoke-virtual {{v1}}, Landroid/graphics/Rect;->height()I

    move-result v4

    :r1_validate_output_size
    invoke-virtual {{v0}}, Landroid/graphics/Bitmap;->getWidth()I

    move-result v2

    if-ne v2, v3, :cond_54

    invoke-virtual {{v0}}, Landroid/graphics/Bitmap;->getHeight()I

    move-result v2

    if-ne v2, v4, :cond_54

"""


def update_method(source, signature, update):
    expression = rf"(?ms)^\.method [^\n]*{re.escape(signature)}\n.*?^\.end method$"
    result, count = re.subn(expression, lambda match: update(match[0]), source)
    if count != 1:
        raise ValueError(f"Expected one reviewed method {signature}; found {count}")
    return result


def retain_frame_controls(method):
    if method.count(HIDE_STOCK_SHELL) != 2:
        raise ValueError("Expected both reviewed shell-button hide calls")
    # Both calls clear the listener. Leave the original click and frame-color listeners intact.
    return method.replace(HIDE_STOCK_SHELL, "")


def validate_frame_output(method):
    # Keep the early source bounds, visible window, session owner and null result checks.
    start = method.index("    invoke-virtual {v0}, Landroid/graphics/Bitmap;->getWidth()I",
                         method.index("->getSaveScreenshotBitmap()"))
    end = method.index("    return-object v0", start)
    return method[:start] + FRAME_SIZE.lstrip("\n") + method[end:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewed_crop", type=Path, help="Reviewed GlobalScreenshot.smali")
    parser.add_argument("output", type=Path, help="New GlobalScreenshot.smali for further review")
    args = parser.parse_args()
    original = args.reviewed_crop.read_bytes()
    if sha256(original).hexdigest() != REVIEWED_CROP:
        parser.error("GlobalScreenshot.smali is not the reviewed R1 owner-bound crop input")
    modified = update_method(
        original.decode(), "r1OpenCrop(Lcom/android/systemui/screenshot/r1port/SosCaptureSession;"
        "Ljava/lang/Runnable;Ljava/lang/Runnable;Z)V", retain_frame_controls)
    modified = update_method(
        modified, "r1SelectedCrop()Landroid/graphics/Bitmap;", validate_frame_output)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(modified)


if __name__ == "__main__":
    main()
