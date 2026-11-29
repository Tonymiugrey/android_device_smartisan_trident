"""Prepare a complete R2 smartisanos.jar for an Android 15 shared library."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile


sys.dont_write_bytecode = True
device = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(device))
from extract_r2_folder_framework import (
    FRAMEWORK_SHA256, JAVA, SMALI, STOCK_SHA256, extract_gallery_intent,
    use_shared_library_classloader,
)
from port_r2_gallery import canonical_smali_digest
from port_shortcuts_location import digest, edit, replace_once


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("source", type=Path)
parser.add_argument("--menu-focus", action="store_true")
parser.add_argument("--menu-title-framework", type=Path)
parser.add_argument("--menu-navigation-insets", action="store_true")
parser.add_argument("--menu-display-mode", action="store_true")
parser.add_argument("--resolver-widgets", action="store_true")
args = parser.parse_args()
if args.resolver_widgets and not args.menu_title_framework:
    parser.error("--resolver-widgets needs --menu-title-framework")
source = args.source
if digest(source) != STOCK_SHA256:
    raise ValueError(f"Unexpected source {source}")

work = Path(os.environ["R1_BUILD_SCRATCH"])


def disassemble(dex, destination, types=()):
    command = [JAVA, "-jar", SMALI / "baksmali.jar", "d",
               "-a", "30", "-j", "3", "--sequential-labels", dex, "-o", destination]
    if types:
        command.extend(("--classes", ",".join(types)))
    subprocess.run(command, check=True)
    return {path.relative_to(destination): canonical_smali_digest(path)
            for path in destination.rglob("*.smali")}


tree = work / "original"
original = disassemble(source, tree)
assert len(original) == 1224
provider = Path("smartisanos/content/FolderContentProvider.smali")
code = tree / provider
code.write_text(use_shared_library_classloader(code.read_text()))
expected = canonical_smali_digest(code)
expected_changes = {provider: expected}

if args.menu_focus:
    menu = Path("smartisanos/app/MenuDialog.smali")
    before = """    invoke-virtual {p0}, Lsmartisanos/app/MenuDialog;->getSmtEx()Landroid/app/DialogSmtEx;

    move-result-object v0

    invoke-virtual {v0}, Landroid/app/DialogSmtEx;->hasFocus()Z

    move-result v0
"""
    after = """    invoke-virtual {p0}, Lsmartisanos/app/MenuDialog;->getWindow()Landroid/view/Window;

    move-result-object v0

    invoke-virtual {v0}, Landroid/view/Window;->getCurrentFocus()Landroid/view/View;

    move-result-object v0
"""
    # OEM uses DecorView.hasFocus() in the key-event path. A15's PhoneWindow
    # returns the focused descendant (or null) from the same DecorView.
    edit(tree / menu, "onKeyEventDown(ILandroid/view/KeyEvent;)Z",
         lambda method: replace_once(method, before, after))
    expected_changes[menu] = canonical_smali_digest(tree / menu)

added = {}
if args.menu_title_framework:
    framework = args.menu_title_framework
    if digest(framework) != FRAMEWORK_SHA256:
        raise ValueError(f"Unexpected R2 framework input: {framework}")
    intent_output = work / "gallery-intent"
    (intent_output / "smartisanos").mkdir(parents=True)
    intent = extract_gallery_intent(framework, work / "gallery-intent-stock", intent_output)
    relative = Path("smartisanos/api/IntentSmt.smali")
    assert relative not in original
    target = tree / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(intent.read_text().replace("\n\n.method ", "\n\n\n# direct methods\n.method ", 1))
    added[relative] = canonical_smali_digest(target)

    tween = "smartisanos/view/animation/TweenInterpolator"
    framework_dex = f"{framework}/classes4.dex"
    tween_probe = work / "tween-outer"
    disassemble(framework_dex, tween_probe, (f"L{tween};",))
    tween_types = {f"L{tween};", *re.findall(
        rf"L{re.escape(tween)}\$[A-Za-z0-9_]+;",
        (tween_probe / f"{tween}.smali").read_text(),
    )}
    tween_tree = work / "tween-family"
    tween_classes = disassemble(framework_dex, tween_tree, sorted(tween_types))
    assert set(tween_classes) == {Path(item[1:-1] + ".smali") for item in tween_types}
    assert not original.keys() & tween_classes.keys()
    for relative, checksum in tween_classes.items():
        target = tree / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((tween_tree / relative).read_bytes())
        added[relative] = checksum

    text_view = "smartisanos/api/TextViewSmt"
    text_tree = work / "text-view"
    text_paths = disassemble(framework_dex, text_tree,
                             (f"L{text_view};", f"L{text_view}$1;"))
    outer = Path(text_view + ".smali")
    inner = Path(text_view + "$1.smali")
    assert set(text_paths) == {outer, inner} and not original.keys() & text_paths.keys()
    text_methods, virtual = (text_tree / outer).read_text().split("\n\n# virtual methods\n")
    method, = re.findall(
        r"(?ms)^\.method public setMaxTextSize\(Landroid/widget/TextView;F\)V\n.*?^\.end method\n",
        virtual,
    )
    start = method.index("    invoke-virtual")
    end = method.index("    .line 74")
    assert "Landroid/widget/TextViewSmtEx;->setMaxTextSize(F)V" in method[start:end]
    method = method[:start] + (
        "    invoke-virtual {p1, p2}, Landroid/widget/TextView;->setSmartisanMaxTextSizePx(F)V\n\n"
    ) + method[end:]
    # Keep the original singleton and expose the one text-size method used by Gallery.
    target = tree / outer
    target.write_text(text_methods + "\n\n# virtual methods\n" + method)
    added[outer] = canonical_smali_digest(target)
    (tree / inner).write_bytes((text_tree / inner).read_bytes())
    added[inner] = text_paths[inner]

    name = "smartisanos/widget/MenuDialogTitleBar"
    names = [name] + [f"{name}${i}" for i in range(1, 5)]
    imported = work / "menu-title"
    found = disassemble(f"{framework}/classes4.dex", imported, [f"L{item};" for item in names])
    assert set(found) == {Path(item + ".smali") for item in names}
    assert not original.keys() & found.keys()
    reflection = work / "reflection"
    helper = Path("android/util/ReflectUtil.smali")
    found_helper = disassemble(f"{framework}/classes3.dex", reflection,
                               ("Landroid/util/ReflectUtil;",))
    assert set(found_helper) == {helper} and helper not in original
    destination = tree / helper
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes((reflection / helper).read_bytes())
    added[helper] = found_helper[helper]

    # Both namespaces are in the same R2 release. The standalone package
    # carries the equivalent title and selector XMLs under package ID 0x02.
    resource_ids = {
        "0x102022b": "0x2080035",  # id/btn_cancel_left
        "0x102022c": "0x2080036",  # id/btn_cancel_right
        "0x10203bb": "0x20800fd",  # id/menu_dialog_title_bar_container
        "0x1080ca7": "0x20200a6",  # drawable/standard_icon_cancel_selector
        "0x1080cb7": "0x20200a5",  # drawable/standard_icon_complete_selector
        "0x10900aa": "0x2060040",  # layout/menu_dialog_title_bar
    }
    seen_ids = set()

    def replace_id(match):
        value = match[0]
        seen_ids.add(value)
        return resource_ids[value]

    pattern = r"\b(?:" + "|".join(resource_ids) + r")\b"
    for relative in found:
        target = tree / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        code = re.sub(pattern, replace_id, (imported / relative).read_text())
        if relative == Path(name + ".smali"):
            unused_attributes = """    .line 76
    sget-object v3, Lcom/android/internal/R$styleable;->MenuDialogTitleBar:[I

    const/4 v4, 0x0

    invoke-virtual {p1, p2, v3, p3, v4}, Landroid/content/Context;->obtainStyledAttributes(Landroid/util/AttributeSet;[III)Landroid/content/res/TypedArray;

    move-result-object v3

    .line 77
    .local v3, "a":Landroid/content/res/TypedArray;
    invoke-virtual {v3}, Landroid/content/res/TypedArray;->recycle()V
"""
            code = replace_once(code, unused_attributes, "    const/4 v4, 0x0\n")
        target.write_text(code)
        added[relative] = canonical_smali_digest(target)
    assert seen_ids == set(resource_ids)

    settings = work / "settings"
    settings_path = Path("smartisanos/api/SettingsSmt.smali")
    assert set(disassemble(f"{framework}/classes4.dex", settings,
                           ("Lsmartisanos/api/SettingsSmt;",))) == {settings_path}
    getter = (settings / settings_path).read_text()
    name, = re.findall(
        r'(?ms)^\.method public static get_ONE_HAND_MODE\(\)Ljava/lang/String;\n'
        r'    \.registers 1\n\s*\.line \d+\n    const-string v0, ("[^"]+")\n'
        r'\s*return-object v0\n\.end method$', getter)
    menu = Path("smartisanos/app/MenuDialog.smali")
    old = """    invoke-static {}, Lsmartisanos/api/SettingsSmt;->getInstance()Lsmartisanos/api/SettingsSmt;

    invoke-static {}, Lsmartisanos/api/SettingsSmt;->get_ONE_HAND_MODE()Ljava/lang/String;

    move-result-object v1"""
    edit(tree / menu, "initLeftRightHands()V",
         lambda method: replace_once(method, old, f"    const-string v1, {name}"))
    edit(tree / menu, "init()V", lambda method: replace_once(
        method, "    const v3, 0x10203bb", "    const v3, 0x20800fd"))
    expected_changes[menu] = canonical_smali_digest(tree / menu)

if args.resolver_widgets:
    framework_dex = f"{args.menu_title_framework}/classes4.dex"
    widget_roots = (
        "Lsmartisanos/view/PagerAdapter", "Lsmartisanos/view/ViewPager",
        "Lsmartisanos/app/IndicatorView", "Lsmartisanos/app/DragGridView",
        "Lsmartisanos/app/BaseResolverDialog", "Lsmartisanos/app/ResolverDialog$ViewHolder",
        "Lsmartisanos/app/share/ShareItem", "Lsmartisanos/util/DeviceType",
    )
    available = subprocess.check_output(
        [JAVA, "-jar", SMALI / "baksmali.jar", "list", "classes", framework_dex],
        text=True,
    ).splitlines()
    wanted = [name for name in available if any(
        name == root + ";" or name.startswith(root + "$") for root in widget_roots)]
    assert len(wanted) == 32
    widgets = work / "resolver-widgets"
    found = disassemble(framework_dex, widgets, wanted)
    assert set(found) == {Path(name[1:-1] + ".smali") for name in wanted}
    assert not original.keys() & found.keys()
    for relative, checksum in found.items():
        target = tree / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((widgets / relative).read_bytes())
        added[relative] = checksum

    indicator = Path("smartisanos/app/IndicatorView.smali")
    code = (tree / indicator).read_text()
    # Use the same R2 dimensions, colors and accessibility strings from package 0x02.
    for old, new in {
        "0x1060154": "0x204007a", "0x1060153": "0x2040079",
        "0x1050107": "0x207009b", "0x1040424": "0x2050092",
    }.items():
        assert old in code
        code = code.replace(old, new)
    code = replace_once(code,
        "    sget-object v6, Lcom/android/internal/R$styleable;->IndicatorView:[I\n",
        """    const v6, 0x2010046

    const v7, 0x2010047

    const v8, 0x2010048

    filled-new-array {v6, v7, v8}, [I

    move-result-object v6
""")
    # The resource package assigns ascending IDs to fillColor, pageColor, radius.
    code = replace_once(code,
        "    const/4 v8, 0x2\n\n    invoke-virtual {v6, v8, v3}",
        "    const/4 v8, 0x1\n\n    invoke-virtual {v6, v8, v3}")
    code = replace_once(code,
        "    invoke-virtual {v6, v2, v4}, Landroid/content/res/TypedArray;->getColor",
        "    const/4 v8, 0x0\n\n    invoke-virtual {v6, v8, v4}, "
        "Landroid/content/res/TypedArray;->getColor")
    code = replace_once(code,
        "    invoke-virtual {v6, v0, v5}, Landroid/content/res/TypedArray;->getDimension",
        "    const/4 v7, 0x2\n\n    invoke-virtual {v6, v7, v5}, "
        "Landroid/content/res/TypedArray;->getDimension")
    (tree / indicator).write_text(code)
    added[indicator] = canonical_smali_digest(tree / indicator)

    # The stock grid and its cell holder consume these same XML layouts in package 0x02.
    for name, resources in {
        "DragGridView": {
            "0x1020340": ("0x20800cb", 2),  # id/icon_image
            "0x105035d": ("0x2070207", 1),  # dimen/view_pager_margin_left
            "0x105035e": ("0x2070208", 1),  # dimen/view_pager_margin_top
        },
        "ResolverDialog$ViewHolder": {
            "0x1020340": ("0x20800cb", 1),  # id/icon_image
            "0x1020343": ("0x20800cc", 1),  # id/icon_text
        },
    }.items():
        relative = Path("smartisanos/app") / (name + ".smali")
        target = tree / relative
        code = target.read_text()
        for old, (new, uses) in resources.items():
            assert code.count(old) == uses, (name, old)
            code = code.replace(old, new)
        target.write_text(code)
        added[relative] = canonical_smali_digest(target)

if args.menu_navigation_insets:
    helper = Path("smartisanos/util/StockMenuNavigationInsets")
    navigation = "Lsmartisanos/util/NavigationBarHelper"
    listener = navigation + "$NavigationBarStatusListener;"
    stub = work / "compile-only/NavigationBarHelper.java"
    stub.parent.mkdir()
    stub.write_text("""package smartisanos.util;

import android.content.Context;

public final class NavigationBarHelper {
    public static native boolean needAutoAdapter(Context context);

    public interface NavigationBarStatusListener {
        void onApplyNavigationBarStatusChange(boolean show);
    }
}
""")
    sdk = Path("prebuilts/sdk/35/public/android.jar")
    classes = work / "insets-java"
    dex = work / "insets-dex"
    classes.mkdir()
    dex.mkdir()
    java = Path(__file__).with_name("StockMenuNavigationInsets.java")
    subprocess.run([JAVA.with_name("javac"), "--release", "11", "-cp", sdk, "-d", classes,
                    java, stub], check=True)
    subprocess.run(["out/host/linux-x86/bin/d8", "--lib", sdk, "--min-api", "30",
                    "--output", dex, classes / helper.with_suffix(".class")], check=True)
    imported = work / "menu-insets"
    found = disassemble(dex / "classes.dex", imported)
    path = helper.with_suffix(".smali")
    assert set(found) == {path} and path not in original
    (tree / path).write_bytes((imported / path).read_bytes())
    added.update(found)

    menu = Path("smartisanos/app/MenuDialog.smali")
    old = (f"    const/4 v1, 0x1\n\n"
           f"    invoke-static {{v0, p0, v1}}, {navigation};->setAutoAdapterNavigationBarEnabled"
           f"(Landroid/view/View;{listener}Z)V")
    new = f"    invoke-static {{v0, p0}}, L{helper};->install(Landroid/view/View;{listener})V"
    edit(tree / menu, "init()V", lambda method: replace_once(method, old, new))
    expected_changes[menu] = canonical_smali_digest(tree / menu)

if args.menu_display_mode:
    old = "Landroid/app/SmtPCUtils;->isValidExtDisplayId(Landroid/content/Context;)Z"
    new = "Landroid/app/SmartisanDisplayMode;->isValidExtDisplayId(Landroid/content/Context;)Z"
    menu = Path("smartisanos/app/MenuDialog.smali")
    navigation = Path("smartisanos/util/NavigationBarHelper.smali")
    for path, signatures in (
            (menu, ("<init>(Landroid/content/Context;)V", "init()V")),
            (navigation, ("needAutoAdapter(Landroid/content/Context;)Z",))):
        for signature in signatures:
            edit(tree / path, signature, lambda method: replace_once(method, old, new))
        expected_changes[path] = canonical_smali_digest(tree / path)

assembled = work / "classes.dex"
subprocess.run([JAVA, "-jar", SMALI / "smali.jar", "a", "-a", "30",
                "-j", "3", tree, "-o", assembled], check=True)
final = disassemble(assembled, work / "readback")
assert final.keys() == original.keys() | added.keys()
assert all(final[path] == digest for path, digest in added.items())
changed = {path: final[path] for path in original if final[path] != original[path]}
if changed != expected_changes:
    raise ValueError(f"Unexpected round-trip changes ({len(changed)} classes): {list(changed)[:12]}")

candidate = Path(os.environ["R1_BUILD_OUTPUT"]) / source.name
with ZipFile(source) as stock, ZipFile(candidate, "x") as output:
    for member in stock.infolist():
        if member.filename == "classes.dex":
            output.writestr(member, assembled.read_bytes())
        else:
            output.writestr(member, stock.read(member))
print(f"Preserved all {len(original)} original classes; added {len(added)} classes")
for path in sorted(changed):
    print(f"Adjusted {path}")
print(candidate)
