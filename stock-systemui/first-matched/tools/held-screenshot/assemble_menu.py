#!/usr/bin/env python3
"""Assemble the R1 held screenshot as an unsigned, review-only SystemUI input."""

import argparse
from copy import copy
from hashlib import sha256
import os
from pathlib import Path
import re
from shutil import copyfile
import subprocess
import sys
from zipfile import ZIP_STORED, ZipFile

from shade_manifest import add_shade_provider, NAME as SHADE_PROVIDER


RECIPE = Path(__file__).resolve().parent
BASE = "9e86a32b530cd809d1c14aec387a1143ec9dd4b5482478d16ae2e9d6f41757ab"
SCREENSHOT = Path("com/android/systemui/screenshot")
SYSTEM_UI = SCREENSHOT.parent
TOAST_ARTWORK = SYSTEM_UI / "statusbar/r1toast/OriginalArtwork.smali"
NOTIFICATION_INFLATER = SYSTEM_UI / "statusbar/notification/NotificationInflater.smali"
NOTIFICATION_TASK = NOTIFICATION_INFLATER.with_name("NotificationInflater$AsyncInflationTask.smali")
METHOD = re.compile(r"(?ms)^\.method .*?^\.end method$")
DEX = re.compile(r"classes(\d*)\.dex$")
SIGNATURE = re.compile(r"META-INF/(?:MANIFEST\.MF|[^/]+\.(?:RSA|SF|DSA|EC))", re.I)
REVIEW_CLASSES = {
    "r1standard/R1StandardScreenshot.smali": "dbd67c3eba48fb2ebee84bdf00ad899326cbc2b0d5e74f653bb52d8a8179a8d7",
    "r1standard/R1StandardScreenshot$Ticket.smali": "0a8f78f436950a80b4054baddca0277b61a659c42da350f808714abd66ac58dc",
    "r1standard/R1CropOldPreview.smali": "c9cb9a9f6b26a1405d286e1d8ed9613aca35e3b7cf1413c41ec2278f75db9818",
}
PREPARED = "scroll/R1ScrollPages$Prepared.smali"
PREPARED_BASE = "19a7836be656372a582885aa3714f4d0054c7e36753ac25ff0fa81ffabeee929"
METHOD_CHANGES = {
    "GlobalScreenshot.smali": {
        "<init>(Landroid/content/Context;Z)V",
        "saveScreenshotInWorkerThread(Ljava/lang/Runnable;)V",
        "prepareForShowScreenshotView(ILjava/lang/Runnable;Ljava/lang/String;Z)V",
        "takeScreenshotBitmap()V",
    },
    "r1standard/R1StandardScreenshot.smali": {"receive(Landroid/os/Message;)Z", "abort()V", "destroy()V"},
    "r1standard/R1StandardScreenshot$Ticket.smali": {"safe()Z"},
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def methods(source):
    return {m.splitlines()[0].rsplit(" ", 1)[1]: m for m in METHOD.findall(source)}


def edit_method(path, method, replacements):
    source = path.read_text()
    previous = methods(source)[method]
    current = previous
    for before, after in replacements:
        assert current.count(before) == 1, (path, method, before)
        current = current.replace(before, after, 1)
    path.write_text(source.replace(previous, current, 1))


def adapt_feedback(tree):
    # Android 15 reserves a dedicated window layer for screenshot feedback.
    edit_method(tree / SCREENSHOT / "GlobalScreenshot.smali",
                "<init>(Landroid/content/Context;Z)V", (
        ("    const/16 v5, 0x7e0\n", "    const/16 v5, 0x7f4\n"),
        ("    const/16 v5, 0x7e4\n", "    const/16 v5, 0x7f4\n"),
    ))

    # The original R1 text layout adds 18 x 10 dp inside the nine-patch.
    # Android 15's app icon shares that content area when it is visible.
    background = "    invoke-virtual {p1, p0}, Landroid/view/View;->setBackground(Landroid/graphics/drawable/Drawable;)V\n"
    edit_method(tree / TOAST_ARTWORK, "apply(Landroid/content/Context;Landroid/view/View;)V", (
        (background, background + """
    new-instance v1, Landroid/graphics/Rect;
    invoke-direct {v1}, Landroid/graphics/Rect;-><init>()V
    invoke-virtual {p0, v1}, Landroid/graphics/drawable/Drawable;->getPadding(Landroid/graphics/Rect;)Z

    invoke-virtual {p1}, Landroid/view/View;->getResources()Landroid/content/res/Resources;
    move-result-object v2
    invoke-virtual {v2}, Landroid/content/res/Resources;->getDisplayMetrics()Landroid/util/DisplayMetrics;
    move-result-object v2
    iget v2, v2, Landroid/util/DisplayMetrics;->density:F
    const/high16 v3, 0x41900000    # 18.0f
    mul-float/2addr v3, v2
    invoke-static {v3}, Ljava/lang/Math;->round(F)I
    move-result v3
    const/high16 v4, 0x41200000    # 10.0f
    mul-float/2addr v4, v2
    invoke-static {v4}, Ljava/lang/Math;->round(F)I
    move-result v4

    const v2, 0x1020006
    invoke-virtual {p1, v2}, Landroid/view/View;->findViewById(I)Landroid/view/View;
    move-result-object v2
    if-eqz v2, :r1_text_only
    invoke-virtual {v2}, Landroid/view/View;->getVisibility()I
    move-result v2
    if-nez v2, :r1_text_only

    const/4 v2, 0x0
    invoke-virtual {v0, v2, v4, v2, v4}, Landroid/widget/TextView;->setPadding(IIII)V
    iget v2, v1, Landroid/graphics/Rect;->left:I
    add-int/2addr v2, v3
    iget v4, v1, Landroid/graphics/Rect;->right:I
    add-int/2addr v4, v3
    iget v3, v1, Landroid/graphics/Rect;->top:I
    iget p0, v1, Landroid/graphics/Rect;->bottom:I
    invoke-virtual {p1, v2, v3, v4, p0}, Landroid/view/View;->setPadding(IIII)V
    goto :r1_toast_font

    :r1_text_only
    invoke-virtual {v0, v3, v4, v3, v4}, Landroid/widget/TextView;->setPadding(IIII)V
    const/16 v2, 0x11
    invoke-virtual {v0, v2}, Landroid/widget/TextView;->setGravity(I)V
    iget v2, v1, Landroid/graphics/Rect;->left:I
    iget v3, v1, Landroid/graphics/Rect;->top:I
    iget v4, v1, Landroid/graphics/Rect;->right:I
    iget p0, v1, Landroid/graphics/Rect;->bottom:I
    invoke-virtual {p1, v2, v3, v4, p0}, Landroid/view/View;->setPadding(IIII)V

    :r1_toast_font
    const/high16 v2, 0x41580000    # 13.5f
    invoke-virtual {v0, v2}, Landroid/widget/TextView;->setTextSize(F)V
"""),
        ("    const p0, -0xd6dadf\n", "    const p0, -0x6694c3\n"),
    ))

    # The original silent channel stays intact. Only its saved-video card uses the full template.
    priority = ("    iget-boolean v2, p0, Lcom/android/systemui/statusbar/notification/"
                "NotificationInflater$AsyncInflationTask;->mIsLowPriority:Z\n")
    edit_method(tree / NOTIFICATION_TASK,
                "doInBackground([Ljava/lang/Void;)Lcom/android/systemui/statusbar/notification/NotificationInflater$InflationProgress;", (
        (priority, priority + """
    if-eqz v2, :r1_keep_priority
    invoke-virtual {v6}, Landroid/content/Context;->getPackageName()Ljava/lang/String;
    move-result-object v7
    const-string v8, "com.smartisanos.screenrecorder"
    invoke-virtual {v8, v7}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v7
    if-eqz v7, :r1_keep_priority
    invoke-virtual {v9}, Landroid/app/Notification;->getChannelId()Ljava/lang/String;
    move-result-object v7
    const-string v8, "screenrecorder_channel_id"
    invoke-virtual {v8, v7}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v7
    if-eqz v7, :r1_keep_priority
    const/4 v2, 0x0

    :r1_keep_priority
"""),
    ))

    # Recognize framework-generated standard text templates from all apps.
    # The stock templates, style and custom-view checks below remain in effect.
    edit_method(tree / NOTIFICATION_INFLATER,
                "isR1CoreTextRemoteView(Landroid/widget/RemoteViews;Landroid/service/notification/StatusBarNotification;)Z", (
        ("""    invoke-virtual {p1}, Landroid/service/notification/StatusBarNotification;->getUid()I

    move-result v0

    invoke-static {v0}, Landroid/os/UserHandle;->getAppId(I)I

    move-result v0

    const/16 v1, 0x3e8

    if-ne v0, v1, :cond_55

""", ""),
    ))


def normalized(source):
    source = re.sub(r"(?m)^(\.field .*:[ZBCSI]) = (?:false|0x0[st]?|0t)$", r"\1", source)
    source = source.replace("const-string/jumbo ", "const-string ")
    pattern = r":(?:(?:cond|goto|try_start|try_end|catch|catchall|pswitch|pswitch_data|sswitch|sswitch_data|array|array_data)_[0-9a-f]+|r1_\w+)(?![A-Za-z0-9_])"

    def labels(match):
        method = match[0]
        order = {label: i for i, label in enumerate(re.findall(rf"(?m)^    ({pattern})$", method))}
        return re.sub(pattern, lambda label: f":ID{order[label[0]]}", method)

    return re.sub(r"(?m)^\s*(?:#[^\n]*)?\n", "", METHOD.sub(labels, source))


def run(*command, **kwargs):
    subprocess.run([str(arg) for arg in command], check=True, **kwargs)


def classes(tool, path):
    data = subprocess.check_output([tool, path])
    return set(re.findall(rb"(?m)^  Class descriptor  : '([^']+)'", data))


def build_companion(checkout, menu, work):
    java = checkout / "prebuilts/jdk/jdk21/linux-x86/bin/java"
    compiler = checkout / "external/kotlinc/bin/kotlinc"
    stdlib = checkout / "external/kotlinc/lib/kotlin-stdlib.jar"
    sdk = checkout / "prebuilts/sdk/current/public/android.jar"
    platform = (checkout / "out/soong/.intermediates/frameworks/base/framework-minus-apex"
                / "android_common/turbine-combined/framework.jar")
    native = (checkout / "frameworks/base/services/core/java/com/android/server/policy/patches"
              / "r1-held-screenshot/framework.patch")
    proof_path = "core/java/com/android/internal/util/R1ScreenshotOwnerProof.java"
    headers_source = work / "header-source"
    headers_source.mkdir()
    run("git", "apply", f"--include={proof_path}", native, cwd=headers_source)
    headers = work / "headers"
    run(java.with_name("javac"), "-J-XX:ActiveProcessorCount=1", "-proc:none",
        "-cp", f"{platform}:{sdk}", "-d", headers, headers_source / proof_path,
        *sorted((RECIPE / "compiler-interfaces").glob("*.java")))
    source = work / "src"
    source.mkdir()
    for original in sorted((RECIPE / "transport").glob("*.*")):
        copyfile(original, source / original.name)
    for name in ("SosCropFrontend.java", "SosCaptureSession.java", "SosHeldScroll.java",
                 "SosHeldEditor.java"):
        copyfile(menu / name, source / name)
    source_out = work / "compiled"
    cp = ":".join(map(str, (headers, platform, sdk, stdlib)))
    run(compiler, "-jvm-target", "1.8", "-cp", cp, "-d", source_out,
        *sorted(source.glob("*")),
        env={**os.environ, "JAVA_OPTS": "-XX:ActiveProcessorCount=1 -Xmx512m"})
    run(java.with_name("javac"), "-J-XX:ActiveProcessorCount=1", "-J-Xmx512m",
        "-proc:none", "-source", "8", "-target", "8", "-cp", f"{source_out}:{cp}",
        "-d", source_out, *sorted(source.glob("*.java")))
    companion = work / "companion.jar"
    run(java.with_name("jar"), "cf", companion, "-C", source_out, ".")
    run(java, "-XX:ActiveProcessorCount=1", "-Xmx512m", "-cp", checkout / "prebuilts/r8/r8.jar",
        "com.android.tools.r8.D8", "--min-api", "35", "--lib", platform, "--classpath", stdlib,
        "--output", work, companion)
    return work / "classes.dex"


def replay_menu(tree, work):
    stock = tree / SCREENSHOT
    run("git", "apply", RECIPE / "stock-patches/crop-transport.patch", cwd=tree)
    for name, fingerprint in REVIEW_CLASSES.items():
        assert digest(stock / name) == fingerprint, name
    framed = work / "GlobalScreenshot-framed.smali"
    doodle = work / "SosCropFrontend-doodle.java"
    joint = work / "menu"
    run(sys.executable, "-B", RECIPE / "port_shell.py", stock / "GlobalScreenshot.smali", framed)
    run(sys.executable, "-B", RECIPE / "port_doodle.py",
        RECIPE / "transport/SosCropFrontend.java", doodle)
    run(sys.executable, "-B", RECIPE / "port_scroll.py", framed, stock / "R1CropSurface.smali",
        doodle, RECIPE / "transport/SosCaptureSession.java", joint)
    return joint


def append_support_query(path):
    assert digest(path) == PREPARED_BASE
    source = path.read_text()
    available = methods(source)["available()Z"]
    capture_gate = """
    invoke-virtual {p0}, Lcom/android/systemui/screenshot/scroll/R1ScrollPages$Prepared;->authorizes()Z

    move-result v1

    if-nez v1, :cond_18

    goto :goto_2a

    .line 61
    :cond_18"""
    assert available.count(capture_gate) == 1
    support = available.replace("available()Z", "hasTarget()Z").replace(capture_gate, "")
    # The removed jump leaves this alias unused. Drop it before round-trip comparison.
    support = support.replace("    :goto_2a\n", "")
    start = methods(source)["start(Lcom/android/systemui/screenshot/scroll/R1A15ScrollClient;)"
                            "Lcom/android/systemui/screenshot/scroll/R1ScrollPages;"]
    path.write_text(source.replace(start, support + "\n\n" + start, 1))


def build_primary(checkout, apk, work):
    java = checkout / "prebuilts/jdk/jdk21/linux-x86/bin/java"
    tools = checkout / "prebuilts/extract-tools/common/smali"
    before = work / "primary.dex"
    tree = work / "primary"
    before.write_bytes(apk.read("classes.dex"))
    command = (java, "-XX:ActiveProcessorCount=2", "-Xmx768m", "-jar")
    run(*command, tools / "baksmali.jar", "d", "-a", "35", "-j", "2", before, "-o", tree)
    original = {p.relative_to(tree): digest(p) for p in tree.rglob("*.smali")}
    originals = {name: methods((tree / SCREENSHOT / name).read_text()) for name in METHOD_CHANGES}
    menu = replay_menu(tree, work)
    for name in ("GlobalScreenshot.smali", "R1CropSurface.smali"):
        copyfile(menu / name, tree / SCREENSHOT / name)
    adapt_feedback(tree)
    for name, previous in originals.items():
        current = methods((tree / SCREENSHOT / name).read_text())
        assert previous.keys() <= current.keys(), name
        assert METHOD_CHANGES[name] == {m for m in previous if previous[m] != current[m]}, name
    append_support_query(tree / SCREENSHOT / PREPARED)
    after = work / "primary-after.dex"
    run(*command, tools / "smali.jar", "a", "-a", "35", "-j", "2", tree, "-o", after)
    readback = work / "primary-readback"
    run(*command, tools / "baksmali.jar", "d", "-a", "35", "-j", "2", after, "-o", readback)
    changed = {SCREENSHOT / p for p in (*REVIEW_CLASSES, "GlobalScreenshot.smali", "R1CropSurface.smali", PREPARED)}
    changed.update((TOAST_ARTWORK, NOTIFICATION_INFLATER, NOTIFICATION_TASK))
    assert set(original) | changed == {p.relative_to(readback) for p in readback.rglob("*.smali")}
    for path in original.keys() - changed:
        emitted = readback / path
        if digest(emitted) != original[path]:
            assert normalized(emitted.read_text()) == normalized((tree / path).read_text()), path
    for path in changed:
        assert normalized((readback / path).read_text()) == normalized((tree / path).read_text()), path
    print(f"PASS exact donor method scope and {len(original.keys() - changed)} other primary classes",
          flush=True)
    return after, menu


def package(checkout, source, primary, companion, work, output):
    host = checkout / "out/host/linux-x86/bin"
    raw = work / "unsigned.apk"
    existing = set()
    with ZipFile(source) as original, ZipFile(raw, "x") as new:
        for entry in original.infolist():
            match = DEX.fullmatch(entry.filename)
            if match:
                file = work / entry.filename
                file.write_bytes(original.read(entry))
                current = classes(host / "dexdump", file)
                assert not (current & existing), entry.filename
                existing.update(current)
            if SIGNATURE.fullmatch(entry.filename):
                continue
            data = original.read(entry)
            if entry.filename == "classes.dex":
                data = primary.read_bytes()
            elif entry.filename == "AndroidManifest.xml":
                data = add_shade_provider(data)
            new.writestr(copy(entry), data)
        definitions = classes(host / "dexdump", companion)
        assert definitions and not (definitions & existing)
        assert all(name.startswith(b"Lcom/android/systemui/screenshot/r1port/")
                   for name in definitions), definitions
        numerals = [int(m[1] or "1") for n in original.namelist() if (m := DEX.fullmatch(n))]
        extra = f"classes{max(numerals) + 1}.dex"
        new.write(companion, extra, compress_type=ZIP_STORED)
    run(host / "zipalign", "-P", "16", "4", raw, output)
    run(host / "zipalign", "-c", "-P", "16", "4", output)
    with ZipFile(source) as original, ZipFile(output) as new:
        expected = {n for n in original.namelist() if not SIGNATURE.fullmatch(n)}
        assert set(new.namelist()) == expected | {extra}
        assert all(new.read(n) == original.read(n)
                   for n in expected - {"classes.dex", "AndroidManifest.xml"})

    def manifest(path):
        return subprocess.check_output([host / "aapt2", "dump", "xmltree", "--file",
                                        "AndroidManifest.xml", path], text=True).splitlines()

    old, new = manifest(source), manifest(output)
    i = next(i for i, text in enumerate(new) if SHADE_PROVIDER in text) - 1
    assert old == new[:i] + new[i + 7:]
    assert all(field in "\n".join(new[i:i + 7]) for field in ("E: provider", "exported(0x01010010)=false",
               "directBootAware(0x01010505)=false", "grantUriPermissions(0x0101001b)=false"))
    print(f"PASS only the selected primary DEX, {len(definitions)} new private classes and one "
          f"private manifest component. {digest(output)} {output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    args = parser.parse_args()
    if digest(args.base) != BASE:
        parser.error("SystemUI is not the pinned formal Android 15 input")
    checkout = Path.cwd()
    work = Path(os.environ["R1_BUILD_SCRATCH"])
    output = Path(os.environ["R1_BUILD_ARTIFACTS"]) / "R1FoundationSystemUI-held-unsigned.apk"
    with ZipFile(args.base) as source:
        primary, menu = build_primary(checkout, source, work)
    companion_dir = work / "companion"
    companion_dir.mkdir()
    companion = build_companion(checkout, menu, companion_dir)
    package(checkout, args.base, primary, companion, work, output)


if __name__ == "__main__":
    main()
