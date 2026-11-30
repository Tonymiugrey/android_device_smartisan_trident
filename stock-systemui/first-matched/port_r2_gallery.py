"""Stage the stock R2 Gallery manifest for the Android 15 local Gallery port."""

from hashlib import file_digest, sha256
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile


AAPT = Path("out/host/linux-x86/bin/aapt2")
PROTO = Path("frameworks/base/tools/aapt2")
ANDROID = "http://schemas.android.com/apk/res/android"
MANIFEST = "AndroidManifest.xml"
MANIFEST_BASE_SHA256 = "be8d8939989a7998a739e67b690480a7bf229900314e88fcda430b395ba90a73"
PLATFORM_BASE_SHA256 = "7e09b9992b57df9606a2a0076a7b74d96aad52d4ce4334cd8c53ef1b788ad11a"
LOCAL_ENTRY_SHA256 = "e309147f68663f863c8a004ff7741ba2a9b69052434e15f76d8e6cba93aa9fbe"
SYSTEM_LIBRARY_BASE_SHA256 = "1b764eb3a5cea2bc035caa60b7a55bd87df3d9f46836d151e2a6938ac1809166"
SHARE_URI_BASE_SHA256 = "c1f2ce992c0729a74d0bd36b6c4b7201538dec4f102cfe6247f47102ce5dd594"
STOCK_SHA256 = "cd03d21585bc3f5bf7a72709c4826f5b59988036669ff82327d9e3826710ced8"
SIGNATURE = re.compile(r"META-INF/(?:MANIFEST\.MF|[^/]+\.(?:SF|RSA|DSA|EC))", re.I)
FOLDER_LIBRARY = "smartisanos.folder"
SMARTISAN_UI_LIBRARY = "org.opensmartisanos.ui"
R2_PLATFORM_RESOURCES_SHA256 = "9dd895fdcba12cf1983a014bab794a93200e7846c1bf6c9233c0c6d6830d0c31"
STOCK_FILTER_MANIFEST_SHA256 = "a38182ab448e88ee2ef463055a45a5b6feeceac7e2dbe0a975149954d85d4340"


def add_stock_filters(apk):
    archive = Path.cwd().parent / "references/analysis/darwin-8.5.3/gallery-stock-filters"
    manifest = (archive / "manifest.json").read_bytes()
    if sha256(manifest).hexdigest() != STOCK_FILTER_MANIFEST_SHA256:
        raise ValueError("Unexpected R2 Gallery filter manifest")
    catalog = []
    for row in json.loads(manifest)["effects"]:
        effect_id = row["effect_id"]
        icon = row["icon"]["file"]
        catalog.append({
            "effectId": effect_id,
            "resourceId": row["resource_id"],
            "name": row["name"],
            "hint": row["hint"],
            "iconUrl": [f"file:///android_asset/stock_filters/icons/{icon}"],
            "fileUrl": [],
        })
        for kind, folder in (("filter", "bundles"), ("icon", "icons")):
            member = row[kind]
            data = (archive / member["file"]).read_bytes()
            if len(data) != member["bytes"] or sha256(data).hexdigest() != member["sha256"]:
                raise ValueError(f"Unexpected R2 filter asset: {member['file']}")
            apk.writestr(f"assets/stock_filters/{folder}/{member['file']}", data)
    apk.writestr("assets/stock_filters/catalog.json", json.dumps(catalog, ensure_ascii=False))


def attribute(element, name):
    return next((a for a in element.attribute if a.namespace_uri == ANDROID and a.name == name),
                None)


def name_of(element):
    name = attribute(element, "name")
    return name.value if name is not None else ""


def edit_manifest(root):
    sdk, = [n.element for n in root.child if n.element.name == "uses-sdk"]
    app, = [n.element for n in root.child if n.element.name == "application"]
    target = attribute(sdk, "targetSdkVersion")
    assert target.compiled_item.prim.int_decimal_value == 28
    target.value = "35"
    target.compiled_item.prim.int_decimal_value = 35

    # The local port has no network transport. Keep network-state inspection available to
    # stock callers while the cloud entry points and local startup are being adapted.
    old_permissions = {
        "android.permission.INTERNET",
        "android.permission.READ_EXTERNAL_STORAGE",
        "android.permission.WRITE_EXTERNAL_STORAGE",
    }
    for index in range(len(root.child) - 1, -1, -1):
        child = root.child[index].element
        if child.name == "uses-permission" and name_of(child) in old_permissions:
            del root.child[index]
    declared = {name_of(n.element) for n in root.child
                if n.element.name == "uses-permission"}
    for medium in ("IMAGES", "VIDEO", "VISUAL_USER_SELECTED"):
        permission_name = "android.permission.READ_MEDIA_" + medium
        if permission_name in declared:
            continue
        permission = root.child.add().element
        permission.name = "uses-permission"
        name = permission.attribute.add(namespace_uri=ANDROID, name="name",
                                        resource_id=0x01010003)
        name.value = permission_name

    for node in app.child:
        component = node.element
        if component.name not in {"activity", "activity-alias", "receiver", "service"}:
            continue
        if not any(child.element.name == "intent-filter" for child in component.child):
            continue
        if attribute(component, "exported") is None:
            # An intent-filter used to imply exported=true. Preserve that behavior only
            # where the OEM already exposed the component; explicit restrictions win.
            exported = component.attribute.add(namespace_uri=ANDROID, name="exported",
                                                resource_id=0x01010010, value="true")
            exported.compiled_item.prim.boolean_value = True


def set_boolean(element, name, resource_id, value):
    entry = attribute(element, name)
    if entry is None:
        entry = element.attribute.add(namespace_uri=ANDROID, name=name, resource_id=resource_id)
    else:
        assert entry.resource_id == resource_id
    entry.value = str(value).lower()
    entry.compiled_item.prim.boolean_value = value


def use_folder_system_library(root):
    app, = [n.element for n in root.child if n.element.name == "application"]
    assert not any(n.element.name == "uses-library" and name_of(n.element) == FOLDER_LIBRARY
                   for n in app.child)
    library = app.child.add().element
    library.name = "uses-library"
    library.attribute.add(namespace_uri=ANDROID, name="name", resource_id=0x01010003,
                          value=FOLDER_LIBRARY)
    set_boolean(library, "required", 0x0101028e, True)


def declare_share_targets(root):
    assert not any(n.element.name == "queries" for n in root.child)
    queries = root.child.add().element
    queries.name = "queries"
    package = queries.child.add().element
    package.name = "package"
    package.attribute.add(namespace_uri=ANDROID, name="name", resource_id=0x01010003,
                          value=SMARTISAN_UI_LIBRARY)
    app, = [n.element for n in root.child if n.element.name == "application"]
    assert not any(n.element.name == "uses-library" and name_of(n.element) == SMARTISAN_UI_LIBRARY
                   for n in app.child)
    library = app.child.add().element
    library.name = "uses-library"
    library.attribute.add(namespace_uri=ANDROID, name="name", resource_id=0x01010003,
                          value=SMARTISAN_UI_LIBRARY)
    set_boolean(library, "required", 0x0101028e, True)
    for action in ("android.intent.action.SEND", "android.intent.action.SEND_MULTIPLE"):
        for mime in ("image/*", "video/*"):
            intent = queries.child.add().element
            intent.name = "intent"
            entry = intent.child.add().element
            entry.name = "action"
            entry.attribute.add(namespace_uri=ANDROID, name="name", resource_id=0x01010003,
                                value=action)
            data = intent.child.add().element
            data.name = "data"
            data.attribute.add(namespace_uri=ANDROID, name="mimeType", resource_id=0x01010026,
                               value=mime)


def prepare_manifest(source, expected=STOCK_SHA256, transform=edit_manifest,
                     filename="R2Gallery-manifest-base.apk", add_resources=None):
    with source.open("rb") as stream:
        assert file_digest(stream, "sha256").hexdigest() == expected, source
    output = Path(os.environ["R1_BUILD_OUTPUT"])
    scratch = Path(os.environ["R1_BUILD_SCRATCH"])
    proto = scratch / "resources-proto"
    proto.mkdir()
    subprocess.run(["protoc", f"--python_out={proto}", PROTO / "Resources.proto",
                    PROTO / "Configuration.proto"], check=True)
    sys.path.insert(0, str(proto))
    from frameworks.base.tools.aapt2.Resources_pb2 import XmlNode

    proto_apk = scratch / "r2-original-proto.apk"
    edited_apk = scratch / "r2-edited-proto.apk"
    binary_apk = scratch / "r2-edited-binary.apk"
    subprocess.run([AAPT, "convert", "--output-format", "proto", "-o", proto_apk, source],
                   check=True)
    with ZipFile(proto_apk) as stock, ZipFile(edited_apk, "x") as edited:
        manifest = XmlNode.FromString(stock.read(MANIFEST))
        transform(manifest.element)
        resources = add_resources(stock) if add_resources is not None else {}
        for member in stock.infolist():
            if not SIGNATURE.fullmatch(member.filename):
                data = (manifest.SerializeToString() if member.filename == MANIFEST
                        else resources.get(member.filename) or stock.read(member))
                edited.writestr(member, data)
        for name in resources.keys() - set(stock.namelist()):
            edited.writestr(name, resources[name])
    subprocess.run([AAPT, "convert", "--output-format", "binary", "-o", binary_apk,
                    edited_apk], check=True)
    candidate = output / filename
    with ZipFile(source) as stock, ZipFile(binary_apk) as edits, ZipFile(candidate, "x") as apk:
        changed = {MANIFEST}
        if resources:
            changed |= {"resources.arsc"} | (resources.keys() - {"resources.pb"})
        members = [m for m in stock.infolist() if not SIGNATURE.fullmatch(m.filename)]
        for member in members:
            owner = edits if member.filename in changed else stock
            apk.writestr(member, owner.read(member.filename))
        added = changed - set(stock.namelist())
        for name in sorted(added):
            apk.writestr(name, edits.read(name))
    with ZipFile(source) as stock, ZipFile(candidate) as apk:
        assert set(apk.namelist()) == {m.filename for m in members} | added
        assert all(apk.read(m.filename) == stock.read(m.filename)
                   for m in members if m.filename not in changed)
    print(candidate)


def stock_location_toast_resources(gallery, framework, work):
    from frameworks.base.tools.aapt2.Resources_pb2 import Reference, ResourceTable, XmlNode

    with framework.open("rb") as stream:
        assert file_digest(stream, "sha256").hexdigest() == R2_PLATFORM_RESOURCES_SHA256, framework
    proto = work / "stock-toast-resources.apk"
    subprocess.run([AAPT, "convert", "--output-format", "proto", "-o", proto, framework],
                   check=True)
    app_table = ResourceTable.FromString(gallery.read("resources.pb"))
    app, = [pkg for pkg in app_table.package if pkg.package_id.id == 0x7f]
    files = {}
    ids = {}
    with ZipFile(proto) as stock:
        table = ResourceTable.FromString(stock.read("resources.pb"))
        platform, = [pkg for pkg in table.package if pkg.package_id.id == 1]
        for kind, name in (("dimen", "toast_text_size"), ("dimen", "toast_y_offset"),
                           ("drawable", "toast_frame_smartisanos"),
                           ("layout", "smartisan_transient_notification")):
            original_type, = [t for t in platform.type if t.name == kind]
            original, = [entry for entry in original_type.entry if entry.name == name]
            target_type, = [t for t in app.type if t.name == kind]
            assert all(entry.name != name for entry in target_type.entry)
            entry_id = max(entry.entry_id.id for entry in target_type.entry) + 1
            added = target_type.entry.add(name=name)
            added.entry_id.id = entry_id
            added.config_value.extend(original.config_value)
            ids[name] = (0x7f << 24) | (target_type.type_id.id << 16) | entry_id
            for config in added.config_value:
                config.value.ClearField("source")
                item = config.value.item
                if item.HasField("file"):
                    path = item.file.path
                    assert path not in gallery.namelist()
                    files[path] = stock.read(path)
                    if kind == "layout":
                        layout_path = path

    layout = XmlNode.FromString(files[layout_path])
    text, = [node.element for node in layout.element.child if node.HasField("element")]
    for element, name, old, resource in (
            (layout.element, "background", 0x0112011a, "toast_frame_smartisanos"),
            (text, "textSize", 0x0105033f, "toast_text_size")):
        attr = attribute(element, name)
        assert attr.compiled_item.ref.id == old
        attr.compiled_item.ref.CopyFrom(Reference(id=ids[resource]))
        attr.ClearField("value")
    files[layout_path] = layout.SerializeToString()
    files["resources.pb"] = app_table.SerializeToString()
    return ids, files


def canonical_smali_digest(path):
    # The OEM explicitly encodes VM-default field values that smali omits on assembly.
    code = path.read_text()
    code = re.sub(r"(?m)^(\.field .*:Z) = false$", r"\1", code)
    code = re.sub(r"(?m)^(\.field .*:I) = 0x0$", r"\1", code)
    code = re.sub(r"(?m)^(\.field .*:(?:L[^\n]+;|\[[^\s]+)) = null$", r"\1", code)
    return sha256(code.encode()).hexdigest()


def use_shared_album_dialog(tree, replace_once):
    dialog = "Lorg/opensmartisanos/ui/app/SmartisanAlertDialog"
    owner = "Lcom/smartisan/gallery/app/InputBucketDialog;"
    includes = set()
    for member in (tree / "com/smartisan/gallery/app").glob("InputBucketDialog*.smali"):
        stock = member.read_text()
        if "Landroid/app/AlertDialog" not in stock:
            continue
        code = stock.replace("Landroid/app/AlertDialog", dialog)
        if member.stem == "InputBucketDialog":
            wrap = ("Lorg/opensmartisanos/ui/runtime/SmartisanUiRuntime;->"
                    "wrapContext(Landroid/content/Context;)Landroid/content/Context;")
            ctor = f"{dialog}$Builder;-><init>(Landroid/content/Context;)V"
            for builder, wrapped in (("v2", "v3"), ("v0", "v1")):
                code = replace_once(code, f"    invoke-direct {{{builder}, v1}}, {ctor}", f"""    invoke-static {{v1}}, {wrap}
    move-result-object {wrapped}
    invoke-direct {{{builder}, {wrapped}}}, {ctor}""")
            # The shared wrapper resolves 0x7f IDs in its own resource APK.
            # Keep Gallery's titles and buttons on the original app context.
            labels = re.compile(rf"(?m)^    invoke-virtual \{{(v[02]), (p2|v1)([^}}]*)\}}, "
                                rf"({re.escape(dialog)}\$Builder;->"
                                r"set(?:Title|PositiveButton|NegativeButton)\()I")

            def use_gallery_text(match):
                builder, text, remaining, method = match.groups()
                return f"""    invoke-direct {{p0, {text}}}, {owner}->galleryDialogText(I)Ljava/lang/CharSequence;
    move-result-object {text}
    invoke-virtual {{{builder}, {text}{remaining}}}, {method}Ljava/lang/CharSequence;"""

            code, count = labels.subn(use_gallery_text, code)
            assert count == 12, count
            code += f"""
.method private galleryDialogText(I)Ljava/lang/CharSequence;
    .registers 3

    iget-object v0, p0, {owner}->mActivity:Lcom/smartisan/gallery/app/GalleryActivity;
    invoke-interface {{v0}}, Lcom/smartisan/gallery/app/GalleryContext;->getAndroidContext()Landroid/content/Context;
    move-result-object v0
    invoke-virtual {{v0, p1}}, Landroid/content/Context;->getText(I)Ljava/lang/CharSequence;
    move-result-object v0
    return-object v0
.end method
"""
        member.write_text(code)
        includes.add(member.stem)
    assert includes == {"InputBucketDialog", "InputBucketDialog$1", "InputBucketDialog$2",
                        "InputBucketDialog$8"}


def prepare_navigation(source):
    sys.dont_write_bytecode = True
    from port_shortcuts_location import (
        GALLERY_TRACKER, JAVA, disassemble, edit, gallery_media_permission, prepare,
        replace_once, write_gallery_local_tracker,
    )

    gallery = "com/smartisan/gallery/app/Gallery.smali"
    media_set = "com/smartisan/gallery/data/MediaSet.smali"
    cloud_observer = "com/smartisan/gallery/util/CloudSync.smali"
    permission_utils = "c/j/b/f/b/j.smali"
    helper = "org/opensmartisanos/gallery/r2/R2GalleryNavigationInsets"
    output = Path(os.environ["R1_BUILD_OUTPUT"])
    scratch = Path(os.environ["R1_BUILD_SCRATCH"])
    classes = scratch / "navigation-java"
    dex = scratch / "navigation-dex"
    classes.mkdir()
    dex.mkdir()
    sdk = Path("prebuilts/sdk/35/public/android.jar")
    java = Path(__file__).with_name("R2GalleryNavigationInsets.java")
    subprocess.run([JAVA.with_name("javac"), "--release", "11", "-cp", sdk,
                    "-d", classes, java], check=True)
    subprocess.run(["out/host/linux-x86/bin/d8", "--lib", sdk, "--min-api", "35",
                    "--output", dex, classes / (helper + ".class")], check=True)

    def replace_navigation_flag(method):
        start = method.index("    sget-boolean v0, Lc/j/b/f/b/c;->c:Z")
        end = method.index("    .line 7\n", start)
        old = method[start:end]
        assert "->setSmartisanNavigationFlag()V" in old
        assert old.count(":cond_1f") == 1
        assert method.count(":cond_1f") == 2 and "    :cond_1f" in method[end:]
        call = f"    invoke-static {{p0}}, L{helper};->install(Landroid/app/Activity;)V\n\n"
        return method[:start] + call + method[end:]

    def patch(tree):
        disassemble(dex / "classes.dex", tree)
        edit(tree / gallery, "onCreate(Landroid/os/Bundle;)V", replace_navigation_flag)
        write_gallery_local_tracker(tree)
        edit(tree / permission_utils, "e(Landroid/content/Context;)Z", gallery_media_permission)
        # Preserve the SOS sync classes and delegates without advertising local
        # Cloud Gallery availability or starting its content observer.
        edit(tree / media_set, "isCloudEnable()Z",
             lambda body: replace_once(body, "const/4 v0, 0x1", "const/4 v0, 0x0"))

        def disable_observer_discovery(body):
            start = body.index('    const-string v1, "com.smartisanos.cloudgallery"')
            assert "->getPackageInfo(" in body[start:]
            return body[:start] + "    return-void\n.end method"

        edit(tree / cloud_observer, "<init>(Landroid/content/Context;)V",
             disable_observer_discovery)

    candidate = output / "navigation"
    candidate.mkdir()
    prepare(source, MANIFEST_BASE_SHA256, patch,
            {gallery, media_set, cloud_observer, permission_utils},
            candidate, output,
            added={helper + ".smali", helper + "$$ExternalSyntheticLambda0.smali", GALLERY_TRACKER},
            dex_entry="classes2.dex", smali_digest=canonical_smali_digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--navigation", action="store_true")
    mode.add_argument("--local-entry", action="store_true")
    mode.add_argument("--system-library", action="store_true")
    mode.add_argument("--window-compat", action="store_true")
    mode.add_argument("--share-uri", action="store_true")
    parser.add_argument("--settings-framework", type=Path, help="Original R2 framework.jar")
    args = parser.parse_args()
    if args.share_uri != (args.settings_framework is not None):
        parser.error("--share-uri and --settings-framework must be used together")
    if args.navigation:
        prepare_navigation(args.source)
    elif args.local_entry:
        prepare_local_entry(args.source)
    elif args.system_library:
        prepare_manifest(args.source, LOCAL_ENTRY_SHA256, use_folder_system_library,
                         "R2GallerySmartisan.apk")
    elif args.window_compat:
        prepare_window_compat(args.source)
    elif args.share_uri:
        prepare_share_uri(args.source, args.settings_framework)
    else:
        prepare_manifest(args.source)


def prepare_local_entry(source):
    sys.dont_write_bytecode = True
    from port_shortcuts_location import edit, prepare, replace_once

    gallery = "com/android/gallery3d/app/Gallery"
    permission_click = gallery + "$b"
    output = Path(os.environ["R1_BUILD_OUTPUT"])
    candidate = output / "local-entry"
    candidate.mkdir()

    def keep_local_launch(body):
        start = body.index("    .line 15\n")
        local = body.index("    .line 26\n", start)
        cloud_checks = body[start:local]
        assert "->f(Landroid/content/Context;)Z" in cloud_checks
        assert "->i(Landroid/content/Context;)Z" in cloud_checks
        local_flags = "    const/4 v2, 0x2\n    const/4 v3, 0x0\n    const/4 v4, 0x1\n\n"
        return body[:start] + local_flags + body[local:]

    def request_media(body):
        old = "    invoke-static {p1}, Lc/j/b/f/b/j;->a(Landroid/app/Activity;)V"
        body = replace_once(body, "    .registers 3", "    .registers 6")
        return replace_once(body, old, """    const-string v0, "android.permission.READ_MEDIA_IMAGES"
    const-string v1, "android.permission.READ_MEDIA_VIDEO"
    const-string v2, "android.permission.READ_MEDIA_VISUAL_USER_SELECTED"
    filled-new-array {v0, v1, v2}, [Ljava/lang/String;
    move-result-object v0
    const/16 v1, 0x5252
    invoke-virtual {p1, v0, v1}, Landroid/app/Activity;->requestPermissions([Ljava/lang/String;I)V""")

    def patch(tree):
        edit(tree / (gallery + ".smali"), "a()Z", keep_local_launch)
        edit(tree / (permission_click + ".smali"), "onClick(Landroid/content/DialogInterface;I)V",
             request_media)

    prepare(source, PLATFORM_BASE_SHA256, patch,
            {gallery + ".smali", permission_click + ".smali"}, candidate, output,
            smali_digest=canonical_smali_digest)


def prepare_window_compat(source):
    sys.dont_write_bytecode = True
    from port_shortcuts_location import edit, prepare, replace_once

    owner = "com/smartisan/gallery/app/AbstractGalleryActivity"
    output = Path(os.environ["R1_BUILD_OUTPUT"])
    candidate = output / "window-compat"
    candidate.mkdir()

    def patch(tree):
        activity = tree / (owner + ".smali")
        # In R2 framework the flag is only stored, copied and parceled.
        # A15 has no corresponding flag. Keep the original resume/render path.
        call = f"    invoke-direct {{p0}}, L{owner};->setDrawDuringAnimation()V\n\n"
        edit(activity, "onResume()V", lambda body: replace_once(body, "    .line 3\n" + call, ""))
        edit(activity, "setDrawDuringAnimation()V", lambda body: "")

    prepare(source, SYSTEM_LIBRARY_BASE_SHA256, patch, {owner + ".smali"}, candidate, output,
            dex_entry="classes2.dex", smali_digest=canonical_smali_digest)


def prepare_share_uri(source, settings_framework):
    sys.dont_write_bytecode = True
    from extract_r2_folder_framework import FRAMEWORK_SHA256, select_methods
    from extract_r2_folder_framework import disassemble as disassemble_classes
    from port_shortcuts_location import JAVA, SMALI, disassemble, edit, prepare, replace_once

    owner = "com/android/gallery3d/photoeditor/PhotoEditor2.smali"
    location_component = "com/android/gallery3d/ui/EditorLocationComponent.smali"
    helper = Path("com/android/gallery3d/photoeditor/StockPhotoEditorShare")
    volume_helper = Path("com/smartisan/gallery/util/StockGalleryStorage")
    gesture_helper = Path("com/android/gallery3d/photoeditor/view/StockEditorGestures")
    filter_helper = Path("com/android/gallery3d/photoeditor/view/StockEditorFilters")
    editor_insets = Path("org/opensmartisanos/gallery/r2/R2GalleryEditorInsets")
    output = Path(os.environ["R1_BUILD_OUTPUT"])
    candidate = output / "share-uri"
    candidate.mkdir()
    work = Path(os.environ["R1_BUILD_SCRATCH"]) / "gallery-share-uri"
    work.mkdir()
    manifest_base = work / source.name
    toast_ids = {}

    def import_toast(gallery):
        ids, resources = stock_location_toast_resources(
            gallery, settings_framework.with_name("framework-res.apk"), work)
        toast_ids.update(ids)
        return resources

    prepare_manifest(source, SHARE_URI_BASE_SHA256, declare_share_targets, manifest_base,
                     add_resources=import_toast)
    with manifest_base.open("rb") as stream:
        manifest_digest = file_digest(stream, "sha256").hexdigest()
    sdk = Path("prebuilts/sdk/35/public/android.jar")
    stub = work / "FileProvider.java"
    stub.write_text("""package androidx.core.content;

import android.content.Context;
import android.net.Uri;
import java.io.File;

public class FileProvider {
    public static native Uri getUriForFile(Context context, String authority, File file);
}
""")
    classes = work / "classes"
    classes.mkdir()
    java = Path(__file__).with_name("r2-gallery")
    subprocess.run([JAVA.with_name("javac"), "--release", "11", "-cp", sdk, "-d", classes,
                    java / "StockPhotoEditorShare.java", java / "StockGalleryStorage.java",
                    java / "StockEditorGestures.java", java / "StockEditorFilters.java",
                    java / "R2GalleryEditorInsets.java", stub],
                   check=True)
    dex = work / "dex"
    dex.mkdir()
    subprocess.run(["out/host/linux-x86/bin/d8", "--lib", sdk,
                    "--classpath", classes, "--min-api", "30", "--output", dex,
                    classes / helper.with_suffix(".class"),
                    classes / volume_helper.with_suffix(".class"),
                    classes / gesture_helper.with_suffix(".class"),
                    classes / filter_helper.with_suffix(".class"),
                    classes / editor_insets.with_suffix(".class")], check=True)
    imported = work / "smali"
    disassemble(dex / "classes.dex", imported)
    assert {p.relative_to(imported) for p in imported.rglob("*.smali")} == {
        helper.with_suffix(".smali"), volume_helper.with_suffix(".smali"),
        gesture_helper.with_suffix(".smali"),
        filter_helper.with_suffix(".smali"),
        editor_insets.with_suffix(".smali"),
        editor_insets.with_name(editor_insets.name + "$$ExternalSyntheticLambda0.smali"),
    }

    # Gallery calls these stock getters for settings keys and calendar defaults.
    # They return literals and need no original settings service in the app.
    with settings_framework.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != FRAMEWORK_SHA256:
            raise ValueError(f"Unexpected R2 framework input: {settings_framework}")
    descriptor = "Lsmartisanos/api/SettingsSmt;"
    stock_settings = disassemble_classes(
        f"{settings_framework}/classes4.dex", work / "stock-settings", descriptor, ("SettingsSmt",),
    )["SettingsSmt"]
    getters = ["public static get_CALENDAR_FIRST_DAY_OF_WEEK_DEFAULT()I"]
    getters.extend(f"public static get_{key}()Ljava/lang/String;" for key in (
        "CALENDAR_KEY_FIRST_DAY_OF_WEEK", "CUSTOM_THUMB_PULLDOWN_WALLPAPER_URI",
        "DISABLE_NOTIFICATION", "LAUNCHER_MODE", "LOCKSCREEN_BACKGROUND", "SCREENSHOT_NOTIFICATION",
    ))
    settings_code = select_methods(stock_settings.read_text(), getters)
    if re.search(r"(?m)^    (?:invoke-|[is]get|new-)", settings_code):
        raise ValueError("Expected R2 Gallery settings getters to return literals")
    settings = imported / "smartisanos/api/SettingsSmt.smali"
    settings.parent.mkdir(parents=True)
    settings.write_text(settings_code)
    extra_dex = work / "classes3.dex"
    subprocess.run([JAVA, "-jar", SMALI / "smali.jar", "assemble", "--api", "30",
                    imported, "-o", extra_dex], check=True)
    roundtrip = disassemble_classes(extra_dex, work / "settings-readback", descriptor,
                                    ("SettingsSmt",))["SettingsSmt"]
    assert select_methods(roundtrip.read_text(), getters) == settings_code

    video_preview = "com/android/gallery3d/videoeditor/VideoTexturePlayer.smali"
    video_player = "com/smartisan/gallery/ui/MediaPlayerWrapper.smali"
    storage_paths = "b/a/l/r.smali"
    media_sync = "com/smartisanos/gallery/data/DatabaseSyncService.smali"
    gallery_view = "com/smartisan/gallery/app/Gallery.smali"
    storage_utils = "com/smartisan/gallery/util/StorageUtils.smali"

    def list_removable_storage(body):
        start = body.index('    const-string v0, "android.os.storage.StorageVolume"')
        assert 'const-string v2, "getVolumeList"' in body[start:]
        assert 'const-string v2, "getPath"' in body[start:]
        assert 'const-string v4, "isRemovable"' in body[start:]
        return body[:start] + """    if-eqz p0, :done

    :start_storage
    invoke-virtual {p0}, Landroid/os/storage/StorageManager;->getStorageVolumes()Ljava/util/List;
    move-result-object v0
    invoke-interface {v0}, Ljava/util/List;->iterator()Ljava/util/Iterator;
    move-result-object v0

    :next_volume
    invoke-interface {v0}, Ljava/util/Iterator;->hasNext()Z
    move-result v1
    if-eqz v1, :done
    invoke-interface {v0}, Ljava/util/Iterator;->next()Ljava/lang/Object;
    move-result-object v1
    check-cast v1, Landroid/os/storage/StorageVolume;
    invoke-virtual {v1}, Landroid/os/storage/StorageVolume;->isRemovable()Z
    move-result v2
    if-eqz v2, :next_volume
    invoke-virtual {v1}, Landroid/os/storage/StorageVolume;->getDirectory()Ljava/io/File;
    move-result-object v1
    if-eqz v1, :next_volume
    invoke-virtual {v1}, Ljava/io/File;->getPath()Ljava/lang/String;
    move-result-object v1
    sget-object v2, Lb/a/l/r;->g:Ljava/util/List;
    invoke-interface {v2, v1}, Ljava/util/List;->add(Ljava/lang/Object;)Z
    goto :next_volume

    :end_storage
    .catch Ljava/lang/RuntimeException; {:start_storage .. :end_storage} :storage_unavailable

    :storage_unavailable
    move-exception v0

    :done
    sget-object p0, Lb/a/l/r;->g:Ljava/util/List;
    return-object p0
.end method"""

    def use_public_media_volume(path, player, level, calls):
        code = path.read_text()
        old = f"invoke-virtual {{{player}, {level}}}, Landroid/media/MediaPlayer;->setVolume(F)V"
        new = f"invoke-virtual {{{player}, {level}, {level}}}, Landroid/media/MediaPlayer;->setVolume(FF)V"
        assert code.count(old) == calls
        path.write_text(code.replace(old, new))

    def register_protected_receiver(body, permission):
        old = "    invoke-virtual {v1, v2, v0}, Landroid/content/Context;->registerReceiver(Landroid/content/BroadcastReceiver;Landroid/content/IntentFilter;)Landroid/content/Intent;"
        new = f"""    move-object v3, v0

    const-string v4, "{permission}"

    const/4 v5, 0x0

    const/4 v6, 0x2

    invoke-virtual/range {{v1 .. v6}}, Landroid/content/Context;->registerReceiver(Landroid/content/BroadcastReceiver;Landroid/content/IntentFilter;Ljava/lang/String;Landroid/os/Handler;I)Landroid/content/Intent;"""
        return replace_once(replace_once(body, ".registers 4", ".registers 8"), old, new)

    def patch(tree):
        editor = tree / owner
        # The stock editor provides its own title_bar_id with cancel and done.
        # A15 can still install a platform ActionBar for the EDIT alias.
        create = "    invoke-super {p0, p1}, Lcom/smartisan/gallery/tool/app/SmartisanActivity;->onCreate(Landroid/os/Bundle;)V"
        no_window_title = """    const/4 v0, 0x1

    invoke-virtual {p0, v0}, Landroid/app/Activity;->requestWindowFeature(I)Z

"""
        edit(editor, "onCreate(Landroid/os/Bundle;)V",
             lambda body: replace_once(body, create, no_window_title + create))
        insets = f"L{editor_insets.as_posix()};"

        def fit_editor_navigation(body):
            anchor = "    invoke-virtual {p0}, Landroid/app/Activity;->getApplicationContext()Landroid/content/Context;"
            assert body.index(anchor) > body.rindex("->setContentView(I)V")
            call = f"    invoke-static {{p0}}, {insets}->install(Landroid/app/Activity;)V\n\n"
            return replace_once(body, anchor, call + anchor)

        edit(editor, "onCreate(Landroid/os/Bundle;)V", fit_editor_navigation)
        for method, argument in (("initializeViews()V", "v0"),
                                 ("onConfigurationChanged(Landroid/content/res/Configuration;)V", "p1")):
            old = (f"    invoke-static {{p0, {argument}}}, Lc/c/b/e/b;"
                   "->a(Landroid/content/Context;Landroid/view/View;)V\n\n")
            edit(editor, method, lambda body: replace_once(body, old, ""))
        navigation_slot = "com/android/gallery3d/photoeditor/view/NavigationBar.smali"
        edit(tree / navigation_slot, "getNavigationHeight()I", lambda body: f""".method public getNavigationHeight()I
    .registers 2

    invoke-static {{p0}}, {insets}->navigationHeight(Landroid/view/View;)I

    move-result v0

    return v0
.end method""")
        # Skip remote catalog initialization and refresh in the offline editor.
        remote_request = """    new-instance v0, Lc/c/b/c/v/f;

    iget-object v1, p0, Lcom/android/gallery3d/photoeditor/PhotoEditor2;->L:Lcom/android/gallery3d/photoeditor/vekotlin/IEffectUpdateListener;

    const-string v2, "9.9.0"

    invoke-direct {v0, p0, v1, v2}, Lc/c/b/c/v/f;-><init>(Landroid/content/Context;Lcom/android/gallery3d/photoeditor/vekotlin/IEffectUpdateListener;Ljava/lang/String;)V

    iput-object v0, p0, Lcom/android/gallery3d/photoeditor/PhotoEditor2;->D:Lc/c/b/c/v/f;"""
        edit(editor, "onCreate(Landroid/os/Bundle;)V",
             lambda body: replace_once(body, remote_request, ""))
        refresh = """    iget-object v0, p0, Lcom/android/gallery3d/photoeditor/PhotoEditor2;->D:Lc/c/b/c/v/f;

    invoke-virtual {v0}, Lc/c/b/c/v/e;->b()V

"""
        edit(editor, "l()V", lambda body: replace_once(body, refresh, ""))
        # The stock tool switch gates only the remote catalog on network consent.
        def select_local_tool(body):
            start = body.index("    .line 2\n")
            end = body.index("    return-void", start)
            assert '"hasObtainedNetPermission"' in body[start:end]
            assert "->show()Landroid/app/AlertDialog;" in body[start:end]
            return body[:start] + f"""    invoke-virtual {{p0, p1}}, L{owner[:-6]};->a(Lc/c/b/c/x/i;)V

""" + body[end:]

        edit(editor, "onModeToolClick(Lc/c/b/c/x/i;)V", select_local_tool)

        effect_policy = "c/c/b/c/v/a.smali"

        def remove_unused_effect_key(body):
            source = re.compile(
                r'const-string p2, "[0-9a-fA-F]{32}"(?=\n\n    \.line 12\n'
                r'    invoke-virtual \{v6, p2\}, Lc/l/a/e/a/a\$b;->a\(Ljava/lang/String;\))')
            body, count = source.subn('const-string p2, ""', body)
            assert count == 1
            return body

        edit(tree / effect_policy, "a(Landroid/content/Context;Ljava/lang/String;)V",
             remove_unused_effect_key)

        menu = "com/android/gallery3d/photoeditor/view/FilterMenuView"
        adapter = menu + "$b"
        entity = "Lcom/android/gallery3d/photoeditor/vekotlin/RemoteEffectEntity;"

        def use_bundled_catalog(body):
            start = body.index("    .line 2\n")
            end = body.index("    .line 4\n", start)
            assert '"FilterPreference"' in body[start:end]
            return body[:start] + f"""    iget-object v0, p0, L{menu};->i:Landroid/content/Context;

    invoke-static {{v0}}, L{filter_helper};->catalog(Landroid/content/Context;)Ljava/lang/String;

    move-result-object v0

    const/4 v1, 0x0

""" + body[end:]

        def prepare_selected_filter(body):
            body = replace_once(body, "    .registers 4", "    .registers 5")
            body = replace_once(body, "    :cond_9\n", f"""    :cond_9
    iget-object v0, p0, L{adapter};->d:L{menu};

    invoke-virtual {{v0}}, Landroid/widget/LinearLayout;->getContext()Landroid/content/Context;

    move-result-object v0

    iget-object v1, p0, L{adapter};->a:Ljava/util/List;

    invoke-interface {{v1, p1}}, Ljava/util/List;->get(I)Ljava/lang/Object;

    move-result-object v1

    check-cast v1, {entity}

    invoke-virtual {{v1}}, {entity}->getEffectId()Ljava/lang/String;

    move-result-object v1

    invoke-static {{v0, v1}}, L{filter_helper};->prepare(Landroid/content/Context;Ljava/lang/String;)Ljava/lang/String;

    move-result-object v2

    if-nez v2, :bundled_filter_ready

    return-void

    :bundled_filter_ready
""")
            start = body.index(f"    iget-object v1, p0, L{adapter};->a:Ljava/util/List;",
                               body.index("    :goto_34\n"))
            end = body.index("    iput-object v1, v0, Lc/c/b/c/r/e;->b:Ljava/lang/String;", start)
            assert "->getUnzipPath()Ljava/lang/String;" in body[start:end]
            return body[:start] + "    move-object v1, v2\n\n" + body[end:]

        edit(tree / (menu + ".smali"), "c()V", use_bundled_catalog)
        edit(tree / (adapter + ".smali"), "a(I)V", prepare_selected_filter)

        gesture = "com/android/gallery3d/photoeditor/view/CommonGestureRecognizer.smali"
        stock_slop = """    invoke-static {}, Lsmartisanos/api/GestureDetectorSmt;->getInstance()Lsmartisanos/api/GestureDetectorSmt;

    move-result-object p2

    iget-object v0, p0, Lcom/android/gallery3d/photoeditor/view/CommonGestureRecognizer;->a:Landroid/view/GestureDetector;

    const/4 v2, 0x4

    invoke-virtual {p2, v0, v2}, Lsmartisanos/api/GestureDetectorSmt;->setUserTouchSlop(Landroid/view/GestureDetector;I)V"""
        a15_slop = f"""    const/4 v2, 0x4

    invoke-static {{p2, v2}}, L{gesture_helper};->setDoodleTouchSlop(Landroid/view/GestureDetector;I)V"""
        edit(tree / gesture, "<init>(Landroid/content/Context;"
             "Lcom/android/gallery3d/photoeditor/view/CommonGestureRecognizer$Listener;)V",
             lambda body: replace_once(body, stock_slop, a15_slop))

        startup = "c/c/b/e/a.smali"
        old_handler = """    new-instance v0, Lc/c/b/e/a$a;

    invoke-direct {v0}, Lc/c/b/e/a$a;-><init>()V

    invoke-static {v0}, Ljava/lang/Thread;->setUncaughtExceptionPreHandler(Ljava/lang/Thread$UncaughtExceptionHandler;)V

"""
        # This pre-handler only logs the OEM build banner. Keep Android's handler.
        edit(tree / startup, "a()V", lambda body: replace_once(body, old_handler, ""))

        # MediaProvider sends scan completion from its own UID.
        edit(tree / "b/a/a/a/k.smali", "c()V",
             lambda body: register_protected_receiver(body, "android.permission.WRITE_MEDIA_STORAGE"))
        gallery_app = "com/android/gallery3d/app/GalleryAppImpl.smali"
        local_sync = """    const-string v0, "application"

    .line 6
    invoke-static {p0, v0}, Lcom/smartisanos/gallery/data/DatabaseSyncService;->startSyncMediaProvider(Landroid/content/Context;Ljava/lang/String;)V

"""
        # Providers can start the process in the background. The original
        # Gallery.onResume already requests this same local MediaStore sync.
        edit(tree / gallery_app, "initialize()V", lambda body: replace_once(body, local_sync, ""))
        use_public_media_volume(tree / video_preview, "p1", "p2", 1)
        edit(tree / storage_paths, "a(Landroid/content/Context;)Ljava/util/List;",
             list_removable_storage)
        old = """    const-string v1, "android.intent.extra.STREAM"

    .line 5
    invoke-virtual {v0, v1, p1}, Landroid/content/Intent;->putExtra(Ljava/lang/String;Landroid/os/Parcelable;)Landroid/content/Intent;"""
        new = f"""    invoke-static {{p0, v0, p1}}, L{helper};->attach(Landroid/content/Context;Landroid/content/Intent;Landroid/net/Uri;)Z

    move-result v1

    if-nez v1, :share_uri_ready

    return-void

    :share_uri_ready"""
        edit(tree / owner, "c(Landroid/net/Uri;)V", lambda body: replace_once(body, old, new))

        def omit_unconsumed_animation_flag(body):
            # R2 only copies/parcels drawDuringAnimation. Neither its window
            # service nor its view drawing code consults this extension flag.
            assert "->set_drawDuringAnimation(Landroid/view/WindowManager$LayoutParams;Z)V" in body
            return """.method public setDrawDuringAnimation()V
    .registers 1
    return-void
.end method"""

        edit(tree / location_component, "setDrawDuringAnimation()V", omit_unconsumed_animation_flag)

        def use_stock_toast_view(body):
            start = body.index("    invoke-static {}, Lsmartisanos/api/ToastSmt;->getInstance()")
            end = body.index("    iput-object v0, p0,", start)
            assert "->makeText(Landroid/content/Context;Ljava/lang/CharSequence;II)" in body[start:end]
            return body[:start] + f"""    invoke-virtual {{p0}}, Landroid/widget/LinearLayout;->getContext()Landroid/content/Context;
    move-result-object v2

    invoke-static {{v2}}, Landroid/view/LayoutInflater;->from(Landroid/content/Context;)Landroid/view/LayoutInflater;
    move-result-object v1
    const v3, {toast_ids["smartisan_transient_notification"]:#x}
    const/4 v4, 0x0
    invoke-virtual {{v1, v3, v4}}, Landroid/view/LayoutInflater;->inflate(ILandroid/view/ViewGroup;)Landroid/view/View;
    move-result-object v1
    const v3, 0x102000b
    invoke-virtual {{v1, v3}}, Landroid/view/View;->findViewById(I)Landroid/view/View;
    move-result-object v3
    check-cast v3, Landroid/widget/TextView;
    invoke-virtual {{v3, v0}}, Landroid/widget/TextView;->setText(Ljava/lang/CharSequence;)V

    new-instance v3, Landroid/widget/Toast;
    invoke-direct {{v3, v2}}, Landroid/widget/Toast;-><init>(Landroid/content/Context;)V
    invoke-virtual {{v3, v1}}, Landroid/widget/Toast;->setView(Landroid/view/View;)V
    invoke-virtual {{v3, v4}}, Landroid/widget/Toast;->setDuration(I)V
    invoke-virtual {{v2}}, Landroid/content/Context;->getResources()Landroid/content/res/Resources;
    move-result-object v0
    const v1, {toast_ids["toast_y_offset"]:#x}
    invoke-virtual {{v0, v1}}, Landroid/content/res/Resources;->getDimensionPixelSize(I)I
    move-result v1
    const/16 v0, 0x51
    invoke-virtual {{v3, v0, v4, v1}}, Landroid/widget/Toast;->setGravity(III)V
    move-object v0, v3

""" + body[end:]

        edit(tree / location_component, "initData()V", use_stock_toast_view)

    editor = work / "editor"
    editor.mkdir()
    changed = {owner, "c/c/b/e/a.smali", "b/a/a/a/k.smali", "com/android/gallery3d/app/GalleryAppImpl.smali",
               "com/android/gallery3d/photoeditor/view/NavigationBar.smali",
               "com/android/gallery3d/photoeditor/view/CommonGestureRecognizer.smali",
               "com/android/gallery3d/photoeditor/view/FilterMenuView.smali",
               "com/android/gallery3d/photoeditor/view/FilterMenuView$b.smali",
               "c/c/b/c/v/a.smali",
               video_preview, storage_paths, location_component}
    prepare(manifest_base, manifest_digest, patch, changed, editor, output,
            smali_digest=canonical_smali_digest)
    editor_apk = editor / source.name
    with editor_apk.open("rb") as stream:
        editor_digest = file_digest(stream, "sha256").hexdigest()
    display_util = "c/j/b/f/b/b.smali"
    gallery_utils = "com/smartisan/gallery/util/GalleryUtils.smali"
    accessibility_view = "com/smartisan/gallery/app/AccessibilityView.smali"
    accessibility_helper = "com/smartisan/gallery/app/AccessibilityView$GalleryAccessibilityHelper.smali"
    media_receiver = "com/smartisanos/picture/service/ServiceReceiver.smali"
    status_bar_receiver = "com/smartisan/gallery/ui/StatusBarClickEvent.smali"
    album_move_task = "com/smartisan/gallery/app/MovePhotosTask.smali"
    navigation_insets = "org/opensmartisanos/gallery/r2/R2GalleryNavigationInsets.smali"
    bucket_cache = "com/smartisanos/gallery/data/BucketCache.smali"
    fixed_navigation = "com/smartisan/gallery/util/FixedNavigationBarUtils.smali"
    nfc_wrapper = "com/smartisan/gallery/app/NfcWrapper.smali"
    photo_sharing = "com/smartisan/gallery/util/ShareUtil.smali"
    album_fragment = "com/smartisan/gallery/app/AlbumFragment.smali"
    photo_fragment = "com/smartisan/gallery/app/PhotoFragment.smali"

    def adapt_gallery_runtime(tree):
        fragment = tree / album_fragment
        owner = "Lcom/smartisan/gallery/app/AlbumFragment;"
        sidebar_available = f"""    invoke-static {{}}, {owner}->hasSidebarDrag()Z
    move-result v0
"""
        # Only the stock Sidebar entry consumes pressure or zoom long presses.
        # On products without that framework class, continue the stock gesture.
        edit(fragment, "onForceTouch(Lcom/smartisan/gallery/ui/SlotView$SlotEvent;Landroid/view/MotionEvent;)Z",
             lambda body: replace_once(body, "    :cond_9\n", """    :cond_9
""" + sidebar_available + "    if-eqz v0, :cond_16\n\n"))
        edit(fragment, "onLongPress(Lcom/smartisan/gallery/ui/SlotView$SlotEvent;FF)V",
             lambda body: replace_once(body, "    if-eqz v1, :cond_4c\n",
                                      "    if-eqz v1, :cond_4c\n\n"
                                      + sidebar_available.replace("v0", "v1")
                                      + "    if-eqz v1, :cond_4c\n"))
        fragment.write_text(fragment.read_text() + """
.method static hasSidebarDrag()Z
    .registers 2

    :try_start
    const-class v0, Lcom/smartisan/gallery/app/AlbumFragment;
    invoke-virtual {v0}, Ljava/lang/Class;->getClassLoader()Ljava/lang/ClassLoader;
    move-result-object v0
    const-string v1, "smartisanos.util.SidebarUtils"
    invoke-virtual {v0, v1}, Ljava/lang/ClassLoader;->loadClass(Ljava/lang/String;)Ljava/lang/Class;
    :try_end
    .catch Ljava/lang/ClassNotFoundException; {:try_start .. :try_end} :unavailable
    .catch Ljava/lang/LinkageError; {:try_start .. :try_end} :unavailable

    const/4 v0, 0x1
    return v0

    :unavailable
    move-exception v0
    const/4 v0, 0x0
    return v0
.end method
""")

        # Photo preview has its own sidebar route, shared by pressure and long press.
        edit(tree / photo_fragment,
             "dragWithHandleForceTouch(Lcom/smartisan/gallery/data/MediaSet;Z)Z",
             lambda body: replace_once(body, "    .line 1\n", f"""    invoke-static {{}}, {owner}->hasSidebarDrag()Z
    move-result v0
    if-nez v0, :sidebar_available
    return v0

    :sidebar_available
    .line 1
"""))

        old = "    invoke-static {p0}, Landroid/app/SmtPCUtils;->isPcMode(Landroid/content/Context;)Z"
        new = """    invoke-static {p0}, Lc/j/b/f/b/b;->a(Landroid/content/Context;)Landroid/view/Display;

    move-result-object p0

    invoke-virtual {p0}, Landroid/view/Display;->getDisplayId()I

    move-result p0

    if-lez p0, :handset_display

    const/4 p0, 0x1

    goto :display_checked

    :handset_display
    const/4 p0, 0x0

    :display_checked"""
        edit(tree / display_util, "b(Landroid/content/Context;)Z", lambda body: replace_once(
            body, old + "\n\n    move-result p0", new))

        def height(body):
            start = body.index("    .line 2\n")
            end = body.index("    .line 4\n", start)
            assert "SmtPCUtils;->getWindowState" in body[start:end]
            return body[:start] + """    invoke-static {p0}, Lc/j/b/f/b/b;->b(Landroid/content/Context;)Z

    move-result v0

    if-eqz v0, :cond_1a

    invoke-virtual {p0}, Landroid/app/Activity;->isInMultiWindowMode()Z

    move-result v0

    if-nez v0, :cond_1a

    const/4 p0, 0x0

    return p0

""" + body[end:]

        edit(tree / gallery_utils, "getStatusBarHeight(Landroid/app/Activity;)I", height)

        platform_helper = "Lcom/android/internal/widget/ExploreByTouchHelper;"
        compat_helper = "Landroidx/customview/widget/ExploreByTouchHelper;"
        path = tree / accessibility_view
        code = replace_once(path.read_text(), platform_helper, compat_helper)
        path.write_text(replace_once(
            code, "invoke-virtual {p0, p1}, Landroid/view/View;->setAccessibilityDelegate(Landroid/view/View$AccessibilityDelegate;)V",
            "invoke-static {p0, p1}, Landroidx/core/view/ViewCompat;->setAccessibilityDelegate(Landroid/view/View;Landroidx/core/view/AccessibilityDelegateCompat;)V",
        ))

        path = tree / accessibility_helper
        code = path.read_text()
        assert code.count(platform_helper) == 2
        path.write_text(code.replace(platform_helper, compat_helper))

        def visible_nodes(body):
            body = replace_once(body, "(Landroid/util/IntArray;)V", "(Ljava/util/List;)V")
            body = replace_once(body, ".registers 5", ".registers 6")
            for register, count in (("v0", 1), ("v1", 2)):
                before = f"    invoke-virtual {{p1, {register}}}, Landroid/util/IntArray;->add(I)V"
                assert body.count(before) == count
                body = body.replace(before, f"""    invoke-static {{{register}}}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object v3

    invoke-interface {{p1, v3}}, Ljava/util/List;->add(Ljava/lang/Object;)Z""")
            return body

        edit(path, "getVisibleVirtualViews(Landroid/util/IntArray;)V", visible_nodes)
        edit(path, "onPopulateNodeForVirtualView(ILandroid/view/accessibility/AccessibilityNodeInfo;)V",
             lambda body: body.replace("Landroid/view/accessibility/AccessibilityNodeInfo;",
                                       "Landroidx/core/view/accessibility/AccessibilityNodeInfoCompat;"))

        def local_media_mount(body):
            # The receiver already runs in the original database service process.
            # In local mode both mount actions only drop this in-memory cache.
            return replace_once(body, "    :cond_13\n", """    :cond_13
    invoke-virtual {v0}, Landroid/content/Intent;->getAction()Ljava/lang/String;

    move-result-object p2

    const-string p0, "com.smartisanos.gallery.KEEP_ACTIVE"

    invoke-virtual {p0, p2}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result p0

    if-eqz p0, :check_media_mount

    return-void

    :check_media_mount
    const-string p0, "android.intent.action.MEDIA_MOUNTED"

    invoke-virtual {p0, p2}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result p0

    if-nez p0, :clear_media_cache

    const-string p0, "android.intent.action.MEDIA_UNMOUNTED"

    invoke-virtual {p0, p2}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result p0

    if-eqz p0, :start_database_service

    :clear_media_cache
    invoke-static {}, Lcom/smartisan/gallery/util/ExternalMediaSetUtils;->clear()V

    return-void

    :start_database_service
""")

        edit(tree / media_receiver, "onReceive(Landroid/content/Context;Landroid/content/Intent;)V",
             local_media_mount)
        use_public_media_volume(tree / video_player, "p1", "v0", 2)

        edit(tree / status_bar_receiver, "resume()V",
             lambda body: register_protected_receiver(body, "android.permission.STATUS_BAR_SERVICE"))

        # MediaProvider already restricts rows to the media the app can read.
        # Use its public state columns before reconciling the OEM local index.
        for method in ("getMediaIdAndPathMap()Ljava/util/HashMap;", "getMediaProvider()Ljava/util/HashSet;"):
            edit(tree / media_sync, method,
                 lambda body: replace_once(
                     replace_once(body, '"isprivate"', '"media_type"'),
                     '"%s is null and (%s = ? OR %s = ?)"',
                     '"%1$s IN (?, ?) AND is_pending = 0 AND is_trashed = 0"',
                 ))

        def use_stock_single_item_when_album_unavailable(body):
            anchor = '    const-string v0, "treat-back-as-up"'
            # Gallery has already verified the item. PhotoPage builds its stock
            # single-item adapter when the optional album path is absent.
            return replace_once(body, anchor, """    const-string v6, "media-set-path"

    invoke-virtual {v2, v6}, Landroid/os/Bundle;->getString(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v7
    if-eqz v7, :view_album_ready

    invoke-virtual {p0}, Lcom/smartisan/gallery/app/AbstractGalleryActivity;->getDataManager()Lcom/smartisan/gallery/data/DataManager;
    move-result-object v8
    invoke-virtual {v8, v7}, Lcom/smartisan/gallery/data/DataManager;->getMediaSet(Ljava/lang/String;)Lcom/smartisan/gallery/data/MediaSet;
    move-result-object v7
    if-nez v7, :view_album_ready

    invoke-virtual {v2, v6}, Landroid/os/Bundle;->remove(Ljava/lang/String;)V
    invoke-virtual {p0}, Lcom/smartisan/gallery/app/AbstractGalleryActivity;->getTabState()Lcom/smartisan/gallery/app/TabState;
    move-result-object v7
    const/4 v8, 0x0
    invoke-virtual {v7, v8}, Lcom/smartisan/gallery/app/TabState;->setCameraRollState(Z)V

    :view_album_ready
""" + anchor)

        edit(tree / gallery_view, "startViewAction(Landroid/content/Intent;)V",
             use_stock_single_item_when_album_unavailable)

        def disable_native_title_before_layout(body):
            anchor = "    invoke-super {p0, p1}, Lcom/smartisan/gallery/app/AbstractGalleryActivity;->onCreate(Landroid/os/Bundle;)V"
            return replace_once(body, anchor, """    const/4 v0, 0x1
    invoke-virtual {p0, v0}, Landroid/app/Activity;->requestWindowFeature(I)Z

""" + anchor)

        edit(tree / gallery_view, "onCreate(Landroid/os/Bundle;)V", disable_native_title_before_layout)

        def omit_local_keepalive(body):
            assert '"com.smartisanos.gallery.KEEP_ACTIVE"' in body
            assert "Landroid/app/AlarmManager;->set" in body
            # KEEP_ACTIVE does no database work. Sending it after the app is
            # idle only attempts a prohibited background service start on A15.
            return """.method private handleResetAlarm()V
    .registers 1

    return-void
.end method
"""

        edit(tree / media_sync, "handleResetAlarm()V", omit_local_keepalive)

        # Local Gallery uses the OEM fallback (state=0, sync=0, status=1)
        # without invoking the disabled Cloud Gallery provider for every bucket.
        def use_local_bucket_state(body):
            old = """    invoke-virtual {v0}, Ljava/io/File;->toString()Ljava/lang/String;

    move-result-object v0

    invoke-direct {p0, p1, v2, v0}, Lcom/smartisanos/gallery/data/BucketCache;->getCloudGalleryBucketState(Landroid/content/Context;ILjava/lang/String;)Lcom/smartisanos/gallery/data/BucketCache$BucketData;

    move-result-object v0"""
            new = """    new-instance v0, Lcom/smartisanos/gallery/data/BucketCache$BucketData;
    const/4 v5, 0x0
    const/4 v6, 0x1
    invoke-direct {v0, p0, v5, v5, v6}, Lcom/smartisanos/gallery/data/BucketCache$BucketData;-><init>(Lcom/smartisanos/gallery/data/BucketCache;III)V"""
            return replace_once(body, old, new)

        edit(tree / bucket_cache,
             "getBucketItem(Landroid/content/Context;Ljava/lang/String;)Lcom/smartisanos/gallery/data/BucketItem;",
             use_local_bucket_state)

        # R2's private flag is unrelated to navigation on the A15 Window.
        # Keep the original public fullscreen and system UI visibility calls.
        def omit_obsolete_fixed_flag(body):
            start = body.index("    const/16 v0, 0x200")
            stop = body.index("    .line 2\n", start)
            assert "->addPrivateFlags(I)V" in body[start:stop]
            return body[:start] + body[stop:]

        def omit_obsolete_flag_reset(body):
            start = body.index("    .line 1\n")
            stop = body.index("    const/16 v0, 0x400", start)
            assert "->privateFlags:I" in body[start:stop]
            return body[:start] + body[stop:]

        edit(tree / fixed_navigation, "fixedNavigationBar(Landroid/view/Window;)V",
             omit_obsolete_fixed_flag)
        edit(tree / fixed_navigation, "resetNavigationBar(Landroid/view/Window;)V",
             omit_obsolete_flag_reset)

        def retire_beam_callback(body):
            assert "->setAppCallback(" in body
            return """.method public destroy()V
    .registers 2
    const/4 v0, 0x0
    iput-object v0, p0, Lcom/smartisan/gallery/app/NfcWrapper;->mNfcAdapter:Landroid/nfc/NfcAdapter;
    return-void
.end method"""

        edit(tree / nfc_wrapper, "destroy()V", retire_beam_callback)

        def use_media_content_uri(body):
            keep = body.index("    invoke-virtual {p0, p1}, Lcom/smartisan/gallery/data/DataManager;->getContentUri")
            assert "Landroid/net/Uri;->fromFile" in body[:keep]
            return body[:body.index("    .line 1\n")] + body[keep:]

        edit(tree / photo_sharing,
             "getMediaItemUri(Lcom/smartisan/gallery/data/DataManager;Lcom/smartisan/gallery/data/Path;)Landroid/net/Uri;",
             use_media_content_uri)

        def open_stock_sharing_dialog(body):
            old_flags = "    invoke-virtual {p1, v0}, Landroid/content/Intent;->setFlags(I)Landroid/content/Intent;"
            body = replace_once(body, old_flags,
                                old_flags.replace("->setFlags(", "->addFlags("))
            start = body.index("    invoke-static {p1, v1}, Landroid/content/Intent;->createChooser")
            end = body.index("    :try_end_3e\n", start)
            assert "->startActivity(Landroid/content/Intent;)V" in body[start:end]
            return body[:start] + f"""    invoke-static {{p1}}, L{helper};->attachMedia(Landroid/content/Intent;)Z
    move-result v1
    if-nez v1, :open_stock_resolver
    return v1

    :open_stock_resolver
    check-cast p0, Landroid/app/Activity;
    new-instance v1, Lsmartisanos/app/ResolverDialog;
    invoke-direct {{v1, p0, p1}}, Lsmartisanos/app/ResolverDialog;-><init>(Landroid/content/Context;Landroid/content/Intent;)V
    invoke-virtual {{v1}}, Lsmartisanos/app/ResolverDialog;->show()V
""" + body[end:]

        edit(tree / photo_sharing,
             "share(Lcom/smartisan/gallery/app/GalleryActivity;Ljava/util/ArrayList;)Z",
             open_stock_sharing_dialog)

        path = tree / storage_utils
        old = "invoke-static {}, Lsmartisanos/api/StorageManagerSmt;->getExternalSdcardPath()Ljava/lang/String;"
        edit(path, "getExternalSdcardPath()Ljava/lang/String;", lambda body: replace_once(body, old,
             f"""invoke-static {{}}, Lcom/smartisan/gallery/app/GSApp;->context()Landroid/content/Context;
    move-result-object v0
    invoke-static {{v0}}, L{volume_helper};->removablePath(Landroid/content/Context;)Ljava/lang/String;"""))
        edit(path, "isExternalEnable()Z", lambda body: replace_once(body, old,
             "invoke-static {}, Lcom/smartisan/gallery/util/StorageUtils;->getExternalSdcardPath()Ljava/lang/String;"))
        # The factory method and its own fallback resolve the same R2 user path.
        edit(path, "getDoppelgangerUserPath()Ljava/lang/String;", lambda body: """.method public static getDoppelgangerUserPath()Ljava/lang/String;
    .registers 1
    const-string v0, "/storage/emulated/10"
    return-object v0
.end method""")

        # Modern MediaProvider can retain the original row and change its path
        # during rename. The R2 post-move delete by that ID would remove the
        # destination. Scan both paths after the stock move and metadata pass.
        move_task = "Lcom/smartisan/gallery/app/MovePhotosTask;"

        def retain_media_store_rename(body):
            start = body.index("    .line 2\n")
            end = body.index("    const/4 p1, 0x1\n", start)
            assert "->updateGalleryPath(ILjava/lang/String;)V" in body[start:end]
            return body[:start] + body[end:]

        def reconcile_moved_files(body):
            start = body.index("    :cond_164\n")
            end = body.index("    :catch_1df\n", start)
            assert "->getContent(Landroid/content/Context;I)Landroid/content/ContentValues;" in body[start:end]
            body = body[:start] + """    :cond_164
    if-nez v6, :has_media_id
    const-string v6, "0"
    :has_media_id
    invoke-virtual {v2, v6}, Ljava/util/HashSet;->add(Ljava/lang/Object;)Z
    invoke-virtual {v0}, Ljava/io/File;->getPath()Ljava/lang/String;
    move-result-object v7
    invoke-virtual {v4, v6, v7}, Ljava/util/HashMap;->put(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;

    invoke-virtual {v3, v11}, Ljava/util/ArrayList;->add(Ljava/lang/Object;)Z
    invoke-virtual {v3, v7}, Ljava/util/ArrayList;->add(Ljava/lang/Object;)Z
    goto :goto_207

""" + body[end:]
            start = body.index("    .line 48\n")
            end = body.index("    .line 50\n", start)
            assert "->removeData(Ljava/util/HashSet;Ljava/util/HashMap;)V" in body[start:end]
            return body[:start] + "    :cond_221\n" + body[end:].replace("    :cond_22a\n", "", 1)

        def scan_moved_paths(body):
            assert "->add(Ljava/util/ArrayList;)V" in body
            return f""".method private addData(Ljava/util/ArrayList;)V
    .registers 6

    iget-object v0, p0, {move_task}->mActivity:Lcom/smartisan/gallery/app/GalleryActivity;
    invoke-interface {{v0}}, Lcom/smartisan/gallery/app/GalleryContext;->getAndroidContext()Landroid/content/Context;
    move-result-object v0

    invoke-virtual {{p1}}, Ljava/util/ArrayList;->size()I
    move-result v1
    new-array v1, v1, [Ljava/lang/String;
    invoke-virtual {{p1, v1}}, Ljava/util/ArrayList;->toArray([Ljava/lang/Object;)[Ljava/lang/Object;
    move-result-object v1
    check-cast v1, [Ljava/lang/String;
    const/4 v2, 0x0
    invoke-static {{v0, v1, v2, v2}}, Landroid/media/MediaScannerConnection;->scanFile(Landroid/content/Context;[Ljava/lang/String;[Ljava/lang/String;Landroid/media/MediaScannerConnection$OnScanCompletedListener;)V
    return-void
.end method"""

        path = tree / album_move_task
        edit(path, "moveFile(ILjava/io/File;Ljava/io/File;)Z", retain_media_store_rename)
        edit(path, "moveInNewThread(Ljava/util/ArrayList;Ljava/lang/String;)V", reconcile_moved_files)
        edit(path, "addData(Ljava/util/ArrayList;)V", scan_moved_paths)
        use_shared_album_dialog(tree, replace_once)

        def dispatch_remaining_navigation_insets(body):
            # The fixed Gallery input embeds the old Java adapter. As in the
            # updated source, child layouts receive insets relative to padding.
            body = replace_once(body, "    .registers 8", "    .registers 10")
            body = replace_once(body, """    iget v0, v0, Landroid/graphics/Insets;->bottom:I

    add-int/2addr p3, v0""", """    iget v2, v0, Landroid/graphics/Insets;->bottom:I

    add-int/2addr p3, v2""")
            return replace_once(body, "    return-object p5", """    iget v1, v0, Landroid/graphics/Insets;->left:I
    iget v2, v0, Landroid/graphics/Insets;->right:I
    iget v3, v0, Landroid/graphics/Insets;->bottom:I
    const/4 v0, 0x0
    invoke-virtual {p5, v1, v0, v2, v3}, Landroid/view/WindowInsets;->inset(IIII)Landroid/view/WindowInsets;
    move-result-object v0
    return-object v0""")

        edit(tree / navigation_insets,
             "lambda$install$0(IIIILandroid/view/View;Landroid/view/WindowInsets;)Landroid/view/WindowInsets;",
             dispatch_remaining_navigation_insets)

    runtime_changes = {display_util, gallery_utils, accessibility_view, accessibility_helper,
                       media_receiver, video_player, status_bar_receiver, media_sync, gallery_view,
                       storage_utils, album_move_task, navigation_insets, bucket_cache,
                       fixed_navigation, nfc_wrapper, photo_sharing, album_fragment, photo_fragment}
    runtime_changes.update(f"com/smartisan/gallery/app/InputBucketDialog{suffix}.smali"
                           for suffix in ("", "$1", "$2", "$8"))
    prepare(editor_apk, editor_digest, adapt_gallery_runtime, runtime_changes, candidate,
            work, dex_entry="classes2.dex", smali_digest=canonical_smali_digest)
    # The first stock DEX already uses every field index. Load the additions in
    # their own DEX with the same app class loader, keeping stock classes in place.
    with ZipFile(candidate / source.name, "a") as apk:
        assert {name for name in apk.namelist() if re.fullmatch(r"classes\d*\.dex", name)} == {
            "classes.dex", "classes2.dex",
        }
        apk.writestr("classes3.dex", extra_dex.read_bytes())
        add_stock_filters(apk)


if __name__ == "__main__":
    main()
