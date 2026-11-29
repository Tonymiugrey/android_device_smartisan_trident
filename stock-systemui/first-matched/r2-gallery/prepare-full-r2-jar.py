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
    FRAMEWORK_SHA256, JAVA, RESOURCES_SHA256, SMALI, STOCK_SHA256, extract_gallery_intent,
    select_methods, use_shared_library_classloader,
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
parser.add_argument("--resolver-dialog-resources", type=Path, nargs=2,
                    metavar=("R2_RESOURCE_APK", "A15_FRAMEWORK_RES_APK"))
args = parser.parse_args()
if args.resolver_widgets and not args.menu_title_framework:
    parser.error("--resolver-widgets needs --menu-title-framework")
if args.resolver_dialog_resources and not args.resolver_widgets:
    parser.error("--resolver-dialog-resources needs --resolver-widgets")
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


def apk_resource_ids(apk):
    with subprocess.Popen(["out/host/linux-x86/bin/aapt2", "dump", "resources", apk],
                          stdout=subprocess.PIPE, text=True) as process:
        resources = {}
        for line in process.stdout:
            match = re.match(r"^    resource (0x[0-9a-f]+) (\S+)", line)
            if match:
                resources[match[2]] = hex(int(match[1], 16))
        if process.wait():
            raise ValueError(f"Cannot read resource table in {apk}")
    return resources


def resolver_round_trip_code(path):
    # Baksmali writes methods in DEX order and regenerates display-only comments
    # and label names. Keep every instruction, literal and referenced branch target.
    quoted = r'"(?:[^"\\]|\\.)*"'
    lines = re.sub(quoted + r"|(?m:#.*$)",
                   lambda item: "" if item[0].startswith("#") else item[0], path.read_text())
    code = "\n".join(line.strip() for line in lines.splitlines() if line.strip())
    signature = r"(?ms)^\.method .*?^\.end method$"
    label_token = re.compile(quoted + r"|(?<!\S):\w+")
    methods = []
    for match in re.finditer(signature, code):
        method = match[0]
        labels = re.findall(r"(?m)^(:\w+)$", method)
        tokens = label_token.findall(method)
        used = [label for label in labels if tokens.count(label) > 1]
        renames = {label: f":label_{index}" for index, label in enumerate(used)}
        method = "\n".join(line for line in method.splitlines()
                           if line not in labels or line in renames)
        methods.append(label_token.sub(lambda token: renames.get(token[0], token[0]), method))
    return re.sub(signature, "", code).strip(), sorted(methods)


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
        "0x1020016": "0x20801b2",  # id/title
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
    exact_types = set()
    if args.resolver_dialog_resources:
        widget_roots += (
            "Lsmartisanos/app/ResolverActivity",
            "Lsmartisanos/app/ResolverDialog",
            "Lsmartisanos/app/RevoneResolverDialog",
        )
        exact_types = {
            "Lsmartisanos/util/OverlayUtils$ActivityApi;",
            "Lsmartisanos/util/PreferredActivityChooseUtils;",
        }
    wanted = [name for name in available if name in exact_types or any(
        name == root + ";" or name.startswith(root + "$") for root in widget_roots)]
    assert len(wanted) == (68 if args.resolver_dialog_resources else 32)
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

if args.resolver_dialog_resources:
    stock_apk, android_apk = args.resolver_dialog_resources
    if digest(stock_apk) != RESOURCES_SHA256:
        raise ValueError(f"Unexpected R2 resource package {stock_apk}")
    shared = apk_resource_ids(stock_apk)
    android = apk_resource_ids(android_apk)
    editor_api = work / "editor-stock-api"
    editor_methods = {
        "VibratorSmt": ("public static vibrateEffect(Landroid/os/Vibrator;I)V",),
        "ViewSmt": (
            "public static isInPinnedZoom(Landroid/view/View;)Z",
            "public static isInSidebarZoom(Landroid/view/View;)Z",
        ),
    }
    disassemble(framework_dex, editor_api,
                [f"Lsmartisanos/api/{name};" for name in editor_methods])
    for name, methods in editor_methods.items():
        relative = Path(f"smartisanos/api/{name}.smali")
        assert relative not in original
        code = select_methods((editor_api / relative).read_text(), methods)
        if name == "VibratorSmt":
            code = replace_once(code, "Landroid/os/VibrationEffect;->get(I)",
                                "Landroid/os/VibrationEffect;->createPredefined(I)")
        else:
            # The handset has neither Smartisan zoom window state. Android
            # picture-in-picture does not represent either stock zoom mode.
            for method in methods:
                predicate = method.split()[2].split("(")[0]
                assert f"ViewRootImplSmtEx;->{predicate}()Z" in code
                start = code.index(f".method {method}\n")
                end = code.index(".end method\n", start) + len(".end method\n")
                code = code[:start] + f""".method {method}
    .registers 2

    const/4 v0, 0x0

    return v0
.end method
""" + code[end:]
        target = tree / relative
        target.write_text(code)
        added[relative] = canonical_smali_digest(target)
    shared_names = {
        "0x1020225": "id/border",
        "0x102026f": "id/confirmCancel",
        "0x1020270": "id/confirmOk",
        "0x1020271": "id/confirmPage",
        "0x1020272": "id/confirmText",
        "0x1020273": "id/confirmZone",
        "0x1020275": "id/container",
        "0x1020276": "id/contentPanel",
        "0x10202c7": "id/dragTip",
        "0x102030f": "id/floatView",
        "0x1020321": "id/gridView",
        "0x1020340": "id/icon_image",
        "0x1020343": "id/icon_text",
        "0x1020359": "id/indicator",
        "0x10203ba": "id/menu_dialog_title_bar",
        "0x10203bb": "id/menu_dialog_title_bar_container",
        "0x10203d9": "id/multi_add_preferr",
        "0x1020515": "id/single_add_preferr",
        "0x10205e8": "id/viewPager",
        "0x1030317": "style/AnimationResolver",
        "0x10402c7": "string/default_app_multi_select_text",
        "0x10402c9": "string/default_app_type_audio",
        "0x10402ca": "string/default_app_type_image",
        "0x10402cb": "string/default_app_type_text",
        "0x10402cc": "string/default_app_type_video",
        "0x1040807": "string/set_default_success",
        "0x10500d4": "dimen/confirm_text_trans_y",
        "0x10500d5": "dimen/confirm_zone_height",
        "0x105013c": "dimen/drag_tip_translation",
        "0x1050164": "dimen/grid_bottom_padding",
        "0x1050165": "dimen/grid_item_height",
        "0x1050178": "dimen/icon_size",
        "0x105017f": "dimen/indicator_min_height",
        "0x105028a": "dimen/resolver_tip_locale_max_text_size",
        "0x105028b": "dimen/resolver_title_max_text_size",
        "0x10502a5": "dimen/revone_dialog_vp_margin_vertical",
        "0x10502bd": "dimen/revone_resolver_dialog_margin_vertical",
        "0x1050311": "dimen/text_max_length_landscape",
        "0x1050312": "dimen/text_max_length_portrait",
        "0x10601a7": "color/icon_shadow",
        "0x1080a6d": "drawable/revone_dialog_bg_main",
        "0x1080a6e": "drawable/revone_dialog_bg_title",
        "0x1090103": "layout/resolver_grid",
        "0x1090104": "layout/resolver_grid_item",
        "0x1090105": "layout/resolver_layout",
        "0x1090116": "layout/revone_resolver_grid",
        "0x1090117": "layout/revone_resolver_grid_item",
        "0x1090118": "layout/revone_resolver_layout",
        "0x1090176": "layout/tablet_resolver_layout",
        "0x10e00f6": "integer/maxGridColumns",
        "0x10e00f7": "integer/maxGridRows",
        "0x10e00fe": "integer/revone_maxGridColumns",
        "0x10e00ff": "integer/revone_maxGridRows",
        "0x10e0100": "integer/revone_minGridRows",
    }
    framework_names = {
        "0x10302d2": "style/Theme.DeviceDefault.Light.Dialog.Alert",
        "0x10304ea": "style/Theme.SosGalleryResolver",
        "0x1040009": "string/no",
        "0x104000a": "string/ok",
        "0x10401d7": "string/r2_gallery_resolver_choose_activity",
        "0x1040588": "string/r2_gallery_resolver_no_applications",
        "0x1040926": "string/r2_gallery_resolver_which_application",
        "0x104092d": "string/r2_gallery_resolver_which_home_application",
        "0x10700cb": "array/r2_gallery_resolver_social_apps",
    }
    resource_ids = {old: shared[name] for old, name in shared_names.items()}
    resource_ids.update({old: android[name] for old, name in framework_names.items()})
    assert all(value.startswith("0x2") for value in (shared[name] for name in shared_names.values()))
    assert all(value.startswith("0x1") for value in (android[name] for name in framework_names.values()))
    # 0x01020400 combines window flags. Its collision with an old ID is incidental.
    pattern = re.compile(r"\b(?:" + "|".join(resource_ids) + r")\b")
    used = set()
    for relative in found:
        if not relative.name.startswith(("ResolverActivity", "ResolverDialog", "RevoneResolverDialog")):
            continue
        target = tree / relative
        code = target.read_text()
        used.update(pattern.findall(code))
        target.write_text(pattern.sub(lambda match: resource_ids[match[0]], code))
        added[relative] = canonical_smali_digest(target)
    assert used == resource_ids.keys()

    intent_helper = Path("smartisanos/util/PreferredActivityChooseUtils.smali")
    code = select_methods((tree / intent_helper).read_text(), (
        "public static makeIntentByFilter(Landroid/content/IntentFilter;)Landroid/content/Intent;",
    ))
    (tree / intent_helper).write_text(code)
    added[intent_helper] = canonical_smali_digest(tree / intent_helper)

    caller = Path("smartisanos/util/OverlayUtils$ActivityApi.smali")
    code = select_methods((tree / caller).read_text(), (
        "public static startAsCaller(Landroid/app/Activity;Landroid/content/Intent;Landroid/os/Bundle;I)Z",
    ))
    start = code.index("    .line 35\n")
    end = code.index("    .line 36\n", start)
    legacy = code[start:end]
    assert "->startActivityAsCaller(Landroid/content/Intent;Landroid/os/Bundle;Landroid/os/IBinder;ZI)V" in legacy
    # A15 removes the result token argument. Keep the original target-security checks.
    code = replace_once(code, legacy, """    .line 35
    const/4 v0, 0x0

    invoke-virtual {p0, p1, p2, v0, p3}, Landroid/app/Activity;->startActivityAsCaller(Landroid/content/Intent;Landroid/os/Bundle;ZI)V

""")
    (tree / caller).write_text(code)
    added[caller] = canonical_smali_digest(tree / caller)

    original_badge = "Lcom/android/internal/util/DoppelgangerUtils;"
    badge_source = work / "resolver-badge"
    badge_sources = disassemble(framework_dex, badge_source, (original_badge,))
    stock_badge, = badge_sources.keys()
    badge = Path("smartisanos/util/ResolverCloneBadge.smali")
    badge_type = "Lsmartisanos/util/ResolverCloneBadge;"
    code = select_methods((badge_source / stock_badge).read_text(), (
        "static constructor <clinit>()V",
        "private static final dp2Pixels(F)I",
        "public static getDoppelgangerBitmap(Landroid/graphics/Bitmap;)Landroid/graphics/Bitmap;",
    )).replace(original_badge, badge_type)
    start = code.index("    .line 40\n    new-instance v0, Ljava/util/HashSet;")
    end = code.index("    return-void\n", start)
    code = replace_once(code, code[start:end], "")
    code = replace_once(code, '.source "DoppelgangerUtils.java"',
        '.source "DoppelgangerUtils.java"\n\n.field public static paint:Landroid/graphics/Paint;')
    badge_id = android["drawable/r2_gallery_resolver_clone_badge"]
    assert badge_id.startswith("0x1")
    code = replace_once(code, "    const v3, 0x108052c", f"    const v3, {badge_id}")
    (tree / badge).write_text(code)
    added[badge] = canonical_smali_digest(tree / badge)

    for name in ("ResolverActivity", "ResolverDialog"):
        relative = Path(f"smartisanos/app/{name}.smali")
        target = tree / relative
        code = replace_once(target.read_text(), "Landroid/app/SmtPCUtils;->isValidExtDisplayId",
                            "Landroid/app/SmartisanDisplayMode;->isValidExtDisplayId")
        notch_query = """    invoke-static {}, Lsmartisanos/api/DisplayUtilsSmt;->getNotchState()I

    move-result v0"""
        if name == "ResolverDialog":
            code = replace_once(code,
                "Landroid/app/ActivityManagerNative;->getDefault()Landroid/app/IActivityManager;",
                "Landroid/app/ActivityManager;->getService()Landroid/app/IActivityManager;")
            # Stock DisplayUtilsSmt returns -1 on Trident before calling the old WMS extension.
            code = replace_once(code, notch_query, "    const/4 v0, -0x1")
        else:
            # This product runs on Trident. The removed adjustment was specific to Delta.
            start = code.index("    .line 152\n" + notch_query)
            end = code.index('    .end local v11    # "display":Landroid/view/Display;', start)
            delta_adjustment = code[start:end]
            assert "->adjustAttributesForDelta(II)V" in delta_adjustment
            code = replace_once(code, delta_adjustment, "")
            obsolete = re.compile(r"(?ms)^\.method private adjustAttributesForDelta\(II\)V\n"
                                  r".*?^\.end method\n\n")
            code, removed = obsolete.subn("", code)
            assert removed == 1
            code = replace_once(code,
                """    invoke-virtual {p0}, Lsmartisanos/app/ResolverActivity;->getMainThreadHandler()Landroid/os/Handler;

    move-result-object v1""",
                "    iget-object v1, v8, Lsmartisanos/app/ResolverActivity;->mHandler:Landroid/os/Handler;")
            code = replace_once(code,
                """    invoke-static {v0}, Lsmartisanos/util/SmtFreeFormStackENTUtils;->isSmtFreeFormMode(Landroid/content/res/Configuration;)Z

    move-result v0

    if-eqz v0, :cond_2""",
                """    iget-object v0, v0, Landroid/content/res/Configuration;->windowConfiguration:Landroid/app/WindowConfiguration;

    invoke-virtual {v0}, Landroid/app/WindowConfiguration;->getWindowingMode()I

    move-result v0

    const/4 v1, 0x5

    if-ne v0, v1, :cond_2""")
        target.write_text(code)
        added[relative] = canonical_smali_digest(target)

    profiles = Path("smartisanos/app/StockResolverProfiles")
    extras = Path("smartisanos/api/StockIntentExtras")
    sdk = Path("prebuilts/sdk/35/system/android.jar")
    classes = work / "resolver-profiles-java"
    dex = work / "resolver-profiles-dex"
    classes.mkdir()
    dex.mkdir()
    java = [Path(__file__).with_name(path.name + ".java") for path in (profiles, extras)]
    subprocess.run([JAVA.with_name("javac"), "--release", "11", "-cp", sdk, "-d", classes,
                    *java], check=True)
    subprocess.run(["out/host/linux-x86/bin/d8", "--lib", sdk, "--min-api", "30",
                    "--output", dex, *(classes / path.with_suffix(".class")
                                      for path in (profiles, extras))], check=True)
    imported = work / "resolver-profiles"
    profile_classes = disassemble(dex / "classes.dex", imported)
    assert set(profile_classes) == {path.with_suffix(".smali") for path in (profiles, extras)}
    assert not original.keys() & profile_classes.keys()
    for helper in profile_classes:
        (tree / helper).write_bytes((imported / helper).read_bytes())
    added.update(profile_classes)

    intent_api = Path("smartisanos/api/IntentSmt.smali")
    stock_intent = work / "gallery-intent-stock" / intent_api
    extra_arguments = "Landroid/content/Intent;Ljava/lang/String;"
    extra_methods = select_methods(stock_intent.read_text(), (
        f"public static getSmtStringExtra({extra_arguments})Ljava/lang/String;",
        *(f"public static putSmtExtra({extra_arguments}{value})V"
          for value in ("Ljava/lang/String;", "I", "Z")),
    ))
    extra_methods = extra_methods[extra_methods.index(".method "):]
    obsolete = """    invoke-virtual {p0}, Landroid/content/Intent;->getSmtEx()Landroid/content/IntentSmtEx;

    move-result-object v0

"""
    assert extra_methods.count(obsolete) == 4
    extra_methods = extra_methods.replace(obsolete, "")
    invoke = re.compile(r"invoke-virtual \{v0, (p1(?:, p2)?)\}, "
                        r"Landroid/content/IntentSmtEx;->(getSmtStringExtra|putSmtExtra)\(")
    extra_methods, replaced = invoke.subn(
        lambda match: f"invoke-static {{p0, {match[1]}}}, L{extras};->{match[2]}(Landroid/content/Intent;",
        extra_methods)
    assert replaced == 4
    target = tree / intent_api
    target.write_text(target.read_text() + "\n" + extra_methods)
    added[intent_api] = canonical_smali_digest(target)

    pm_singleton = "    invoke-static {}, Lsmartisanos/api/PackageManagerSmt;->getInstance()Lsmartisanos/api/PackageManagerSmt;"
    resolve_info_singleton = "    invoke-static {}, Lsmartisanos/api/ResolveInfoSmt;->getInstance()Lsmartisanos/api/ResolveInfoSmt;"
    for dialog_name, pm_accessor, store_helper, store_result in (
            ("ResolverDialog", 700, "v2", "v3"),
            ("RevoneResolverDialog", 1300, "v4", "v5")):
        dialog = Path(f"smartisanos/app/{dialog_name}.smali")
        clone_field = f"Lsmartisanos/app/{dialog_name};->mCloneUserId:I"
        context_field = f"Lsmartisanos/app/{dialog_name};->mContext:Landroid/content/Context;"
        lookup = f"L{profiles};->findCloneUserId(Landroid/content/Context;)I"
        field_after_clone = ("mConfirmPage:Landroid/view/View;" if dialog_name == "ResolverDialog"
                             else "mConfirmZoneHeight:I")
        field_after_clone = ".field private " + field_after_clone
        code = replace_once((tree / dialog).read_text(), field_after_clone,
                            ".field mCloneUserId:I\n\n" + field_after_clone)
        init_context = f"    iput-object v8, v7, {context_field}"
        code = replace_once(code, init_context,
            f"""{init_context}

    invoke-static {{v8}}, {lookup}

    move-result v0

    iput v0, v7, {clone_field}""")
        code = replace_once(code, "    const/16 v1, 0xa\n\n    if-ne p3, v1, :cond_0",
            f"""    iget v1, p0, {clone_field}

    if-ltz v1, :cond_0

    if-ne p3, v1, :cond_0""")
        if dialog_name == "ResolverDialog":
            code = replace_once(code,
                "    sget-object v2, Landroid/os/UserHandleSmtEx;->DOPPELGANGER:Landroid/os/UserHandle;",
                """    invoke-static {p3}, Landroid/os/UserHandle;->of(I)Landroid/os/UserHandle;

    move-result-object v2""")
            method = code.index(".method private startAsCaller(")
            start = code.index("    .line 731\n", method)
            end = code.index(".end method", start)
            reflective = code[start:end]
            assert '"smartisanos.util.OverlayUtils$ActivityApi"' in reflective
            assert '"startAsCaller"' in reflective
            code = replace_once(code, reflective, """    .line 731
    invoke-static {p1, p2, p3, p4}, Lsmartisanos/util/OverlayUtils$ActivityApi;->startAsCaller(Landroid/app/Activity;Landroid/content/Intent;Landroid/os/Bundle;I)Z

    move-result v0

    return v0
""")
            option_register, scratch_register = "v5", "v6"
            option_condition, activity_register = "cond_2", "v3"
            initial_bundle = "    const/4 v2, 0x0\n\n"
        else:
            code = replace_once(code, original_badge + "->getDoppelgangerBitmap",
                                badge_type + "->getDoppelgangerBitmap")
            option_register, scratch_register = "v4", "v5"
            option_condition, activity_register = "cond_3", "v2"
            initial_bundle = ""

        position = code.index(".method private safelyStartActivityInternal(")
        start = code.index('    .local v0, "km":Landroid/app/KeyguardManager;', position)
        end = code.index("    :cond_1\n    :goto_0\n", start)
        keyguard_wait = code[start:end]
        assert "keyguardWaitingForActivityDrawn" in keyguard_wait
        code = replace_once(code, keyguard_wait,
            '    .local v0, "km":Landroid/app/KeyguardManager;\n' + initial_bundle)
        old_options = f"""    :{option_condition}
    iget-object {activity_register}, p0, Lsmartisanos/app/{dialog_name};->mResolverActivity:Lsmartisanos/app/ResolverActivity;"""
        code = replace_once(code, old_options, f"""    :{option_condition}
    invoke-virtual {{v0}}, Landroid/app/KeyguardManager;->isKeyguardLocked()Z

    move-result {scratch_register}

    if-eqz {scratch_register}, :no_dismiss_after_draw

    if-nez {option_register}, :have_dismiss_options

    invoke-static {{}}, Landroid/app/ActivityOptions;->makeBasic()Landroid/app/ActivityOptions;

    move-result-object {option_register}

    :have_dismiss_options
    const/4 {scratch_register}, 0x1

    invoke-virtual {{{option_register}, {scratch_register}}}, Landroid/app/ActivityOptions;->setSmartisanKeyguardDismissAfterDraw(Z)V

    :no_dismiss_after_draw
    iget-object {activity_register}, p0, Lsmartisanos/app/{dialog_name};->mResolverActivity:Lsmartisanos/app/ResolverActivity;""")
        start = code.index(".method public safelyStartActivity(Landroid/content/Intent;)V\n")
        end = code.index(".end method", start) + len(".end method")
        launch = code[start:end]
        assert '"smartisanos.app.StrictModeApi"' in launch
        assert '"disableDeathOnFileUriExposure"' in launch
        code = replace_once(code, launch, f""".method public safelyStartActivity(Landroid/content/Intent;)V
    .registers 2
    .param p1, "intent"    # Landroid/content/Intent;

    invoke-direct {{p0, p1}}, Lsmartisanos/app/{dialog_name};->safelyStartActivityInternal(Landroid/content/Intent;)V

    return-void
.end method""")
        assert "Landroid/util/ReflectUtil;" not in code
        history = "Landroid/app/SmartisanResolverHistory;"
        start = code.index(pm_singleton)
        end = code.index("\n", code.index("->updateChosenActivities(", start))
        update = code[start:end]
        assert "->updateChosenActivities(" in update and "->get_chosenPriority(" in update
        code = replace_once(code, update,
            f"    invoke-static {{v2}}, {history}->record(Landroid/content/pm/ResolveInfo;)V")
        recommendations = "Landroid/app/SmartisanResolverRecommendations;"
        code = replace_once(code, resolve_info_singleton
            + f"\n\n    move-result-object {store_helper}\n\n", "")
        code = replace_once(code,
            f"    invoke-virtual {{{store_helper}, {store_result}}}, Lsmartisanos/api/ResolveInfoSmt;->get_isSearchPackagesInfo(Landroid/content/pm/ResolveInfo;)Z",
            f"    invoke-static {{{store_result}}}, {recommendations}->isStoreResult(Landroid/content/pm/ResolveInfo;)Z")
        (tree / dialog).write_text(code)
        added[dialog] = canonical_smali_digest(tree / dialog)

        builder = Path(f"smartisanos/app/{dialog_name}$ResolveInfoListBuilder.smali")
        outer = f"Lsmartisanos/app/{dialog_name}$ResolveInfoListBuilder;->this$0:Lsmartisanos/app/{dialog_name};"
        context = f"Lsmartisanos/app/{dialog_name};->access$200(Lsmartisanos/app/{dialog_name};)Landroid/content/Context;"
        installed = f"L{profiles};->getInstalledPackages(Landroid/content/Context;I)Ljava/util/List;"
        query = f"""    invoke-static {{p1}}, Lsmartisanos/app/{dialog_name};->access${pm_accessor}(Lsmartisanos/app/{dialog_name};)Landroid/content/pm/PackageManager;

    move-result-object p1

    const/4 v1, 0x0

    const/16 v2, 0xa

    invoke-virtual {{p1, v1, v2}}, Landroid/content/pm/PackageManager;->getInstalledPackagesAsUser(II)Ljava/util/List;"""
        code = replace_once((tree / builder).read_text(), query,
            f"""    iget v2, p1, {clone_field}

    if-ltz v2, :cond_1

    invoke-static {{p1}}, {context}

    move-result-object p1

    invoke-static {{p1, v2}}, {installed}""")
        for register in ("v1", "v7"):
            code = replace_once(code, f"    const/16 {register}, 0xa",
                f"""    iget-object {register}, p0, {outer}

    iget {register}, {register}, {clone_field}""")
        start_sort = f"    new-instance v2, Lsmartisanos/app/{dialog_name}$ResolveInfoListBuilder$ResolverComparator;"
        code = replace_once(code, start_sort,
            f"""    invoke-static {{v8}}, {history}->load(Ljava/util/List;)V

{start_sort}""")
        start = code.index(pm_singleton)
        end = code.index("    move-result-object v0\n\n    iput-object v0, p0,", start)
        original_recommendations = code[start:end]
        assert "->getRecommendedPackages(" in original_recommendations
        code = replace_once(code, original_recommendations,
            f"""    iget-object v2, p0, Lsmartisanos/app/{dialog_name}$ResolveInfoListBuilder;->mIntent:Landroid/content/Intent;

    invoke-static {{v2}}, {recommendations}->find(Landroid/content/Intent;)Ljava/util/List;

""")
        result = f"""    move-result-object v0

    iput-object v0, v6, Lsmartisanos/app/{dialog_name}$ResolveInfoListBuilder;->mOrigResolveList:Ljava/util/List;"""
        code = replace_once(code, result,
            f"""    move-result-object v0

    iget-object v3, v6, {outer}

    invoke-static {{v3}}, {context}

    move-result-object v3

    iget-object v4, v6, Lsmartisanos/app/{dialog_name}$ResolveInfoListBuilder;->mRecommendedPackages:Ljava/util/List;

    invoke-static {{v3, v0, v4}}, {recommendations}->addStoreResult(Landroid/content/Context;Ljava/util/List;Ljava/util/List;)Ljava/util/List;

{result}""")
        (tree / builder).write_text(code)
        added[builder] = canonical_smali_digest(tree / builder)

        comparator = Path(f"smartisanos/app/{dialog_name}$ResolveInfoListBuilder$ResolverComparator.smali")
        target = tree / comparator
        rank_read = re.compile(
            r"    iget-object (v[01]), p0, [^\n]+->mResolveInfoSmt:Lsmartisanos/api/ResolveInfoSmt;\n\n"
            r"    invoke-virtual \{\1, (p[12])\}, Lsmartisanos/api/ResolveInfoSmt;->get_chosenPriority"
            r"\(Landroid/content/pm/ResolveInfo;\)I")
        code, ranked = rank_read.subn(
            lambda match: f"    invoke-static {{{match[2]}}}, {history}->getCount(Landroid/content/pm/ResolveInfo;)I",
            target.read_text())
        assert ranked == 4
        store_read = re.compile(
            r"    iget-object (v[01]), p0, [^\n]+->mResolveInfoSmt:Lsmartisanos/api/ResolveInfoSmt;\n\n"
            r"    invoke-virtual \{\1, (p[12])\}, Lsmartisanos/api/ResolveInfoSmt;->get_isSearchPackagesInfo"
            r"\(Landroid/content/pm/ResolveInfo;\)Z")
        code, store_results = store_read.subn(
            lambda match: f"    invoke-static {{{match[2]}}}, {recommendations}->isStoreResult(Landroid/content/pm/ResolveInfo;)Z",
            code)
        assert store_results == 3
        code = replace_once(code, ".field private final mResolveInfoSmt:Lsmartisanos/api/ResolveInfoSmt;\n", "")
        old_resolve_info = resolve_info_singleton + f"""

    move-result-object p1

    iput-object p1, p0, Lsmartisanos/app/{dialog_name}$ResolveInfoListBuilder$ResolverComparator;->mResolveInfoSmt:Lsmartisanos/api/ResolveInfoSmt;

"""
        code = replace_once(code, old_resolve_info, "")
        target.write_text(code)
        added[comparator] = canonical_smali_digest(target)

    resolver = Path("smartisanos/app/ResolverDialog.smali")
    # This dialog belongs to the Gallery process. Its own user is the default
    # launch user. Asking ActivityManager for the foreground user requires a
    # cross-user permission that Android 15 does not grant to this Gallery.
    code = replace_once((tree / resolver).read_text(),
                        "Landroid/app/ActivityManager;->getCurrentUser()I",
                        "Landroid/os/UserHandle;->myUserId()I")
    (tree / resolver).write_text(code)
    added[resolver] = canonical_smali_digest(tree / resolver)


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

    popup = Path("smartisanos/tablet/widget/SmartisanPopupWindowBase.smali")
    stock_anchor_location = """    invoke-static {}, Lsmartisanos/api/ViewSmt;->getInstance()Lsmartisanos/api/ViewSmt;

    move-result-object v4

    invoke-virtual {v4, p3}, Lsmartisanos/api/ViewSmt;->getRealLocationOnScreen(Landroid/view/View;)[I

    move-result-object v4"""
    # A15 already returns the position in display coordinates. The R2 desktop
    # adjustment compensated for its own app frame, which A15 doesn't use.
    anchor_location = """    new-array v4, v1, [I

    invoke-virtual {p3, v4}, Landroid/view/View;->getLocationOnScreen([I)V"""
    edit(tree / popup, "adjustArrowPosition(Landroid/widget/PopupWindow;"
         "Landroid/view/View;Landroid/view/View;)V",
         lambda method: replace_once(method, stock_anchor_location, anchor_location))
    edit(tree / popup, "show(II)V", lambda method: replace_once(method, old, new))
    stock_desktop_popup = """    invoke-static {}, Lsmartisanos/api/PopupWindowSmt;->getInstance()Lsmartisanos/api/PopupWindowSmt;

    move-result-object v3

    const/4 v4, 0x1

    invoke-virtual {v3, v2, v4}, Lsmartisanos/api/PopupWindowSmt;->setSmtExtDisplay(Landroid/widget/PopupWindow;Z)V

    .line 75
    invoke-static {}, Lsmartisanos/api/PopupWindowSmt;->getInstance()Lsmartisanos/api/PopupWindowSmt;

    move-result-object v3

    invoke-virtual {v3, v2, v4}, Lsmartisanos/api/PopupWindowSmt;->setSmtDynamicOffset(Landroid/widget/PopupWindow;Z)V"""
    # A15 showAsDropDown tracks its anchor's display, scroll and layout.
    edit(tree / popup, "createPopupWindow(Landroid/view/View;)Landroid/widget/PopupWindow;",
         lambda method: replace_once(method, stock_desktop_popup, "    const/4 v4, 0x1"))
    expected_changes[popup] = canonical_smali_digest(tree / popup)

switch = Path("smartisanos/widget/SwitchEx.smali")
switch_callback = switch.with_name("SwitchEx$ResourceCallback.smali")
remote_callback = """    invoke-static {}, Lsmartisanos/api/ResourcesSmt;->getInstance()Lsmartisanos/api/ResourcesSmt;

    move-result-object v0

    invoke-static {}, Landroid/content/res/Resources;->getSystem()Landroid/content/res/Resources;

    move-result-object v1

    sget-object v2, Lsmartisanos/widget/SwitchEx;->sResourceCallback:Lsmartisanos/widget/SwitchEx$ResourceCallback;

    invoke-virtual {v0, v1, v2}, Lsmartisanos/api/ResourcesSmt;->addResourceCallback(Landroid/content/res/Resources;Landroid/content/res/IResourcesCallbackSmto;)V

"""
edit(tree / switch, "<init>(Landroid/content/Context;Landroid/util/AttributeSet;I)V",
     lambda method: replace_once(method, remote_callback, ""))
edit(tree / switch, "checkVibratePermission()Z", lambda method: replace_once(method,
     "Lsmartisanos/util/LogTag;->d(Ljava/lang/String;Ljava/lang/String;)V",
     "Landroid/util/Log;->d(Ljava/lang/String;Ljava/lang/String;)I"))
edit(tree / switch, "setChecked(ZZZ)V", lambda method: replace_once(method,
     "Landroid/app/SmtPCUtils;->isValidExtDisplayId(Landroid/content/Context;)Z",
     "Landroid/app/SmartisanDisplayMode;->isValidExtDisplayId(Landroid/content/Context;)Z"))
callback = tree / switch_callback
callback.write_text(replace_once(callback.read_text(),
    "# interfaces\n.implements Landroid/content/res/IResourcesCallbackSmto;\n\n", ""))
view = tree / switch
code = view.read_text()
assert " onConfigurationChanged(" not in code
after_configuration = ".method protected onDetachedFromWindow()V"
configuration = """.method protected onConfigurationChanged(Landroid/content/res/Configuration;)V
    .registers 3

    invoke-super {p0, p1}, Landroid/widget/CheckBox;->onConfigurationChanged(Landroid/content/res/Configuration;)V

    sget-object v0, Lsmartisanos/widget/SwitchEx;->sResourceCallback:Lsmartisanos/widget/SwitchEx$ResourceCallback;

    invoke-virtual {v0}, Lsmartisanos/widget/SwitchEx$ResourceCallback;->clearCaches()V

    invoke-virtual {p0}, Landroid/view/View;->requestLayout()V

    invoke-virtual {p0}, Landroid/view/View;->invalidate()V

    return-void
.end method

"""
view.write_text(replace_once(code, after_configuration, configuration + after_configuration))
for path in (switch, switch_callback):
    expected_changes[path] = canonical_smali_digest(tree / path)

assembled = work / "classes.dex"
subprocess.run([JAVA, "-jar", SMALI / "smali.jar", "a", "-a", "30",
                "-j", "3", tree, "-o", assembled], check=True)
final = disassemble(assembled, work / "readback")
assert final.keys() == original.keys() | added.keys()
reformatted = {path for path, digest in added.items() if final[path] != digest}
if args.resolver_dialog_resources:
    for path in tuple(reformatted):
        if resolver_round_trip_code(tree / path) == resolver_round_trip_code(work / "readback" / path):
            reformatted.remove(path)
assert not reformatted, sorted(reformatted)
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
