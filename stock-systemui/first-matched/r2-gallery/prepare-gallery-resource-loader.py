"""Put the Android 15 stock-resource loader before the original Gallery providers."""

import os
from pathlib import Path
import subprocess
import sys


sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from port_r2_gallery import canonical_smali_digest
from port_shortcuts_location import JAVA, disassemble, prepare


source = Path(sys.argv[1])
stock_apk_hash = "645560ad848bd7fcfc051955208a7b44b74d09cbed84899e8d04d5b9c304e1db"
scratch = Path(os.environ["R1_BUILD_SCRATCH"])
output = Path(os.environ["R1_BUILD_OUTPUT"])
artifact = Path(os.environ["R1_BUILD_ARTIFACTS"])
classes = scratch / "java"
dex = scratch / "loader-dex"
classes.mkdir()
dex.mkdir()

sdk = Path("prebuilts/sdk/35/public/android.jar")
java = Path(__file__).with_name("StockGalleryResources.java")
loader = "org/opensmartisanos/gallery/r2/StockGalleryResources"
subprocess.run([JAVA.with_name("javac"), "--release", "11", "-cp", sdk, "-d", classes, java],
               check=True)
subprocess.run(["out/host/linux-x86/bin/d8", "--lib", sdk, "--min-api", "30", "--output", dex,
                classes / (loader + ".class")], check=True)

application = Path("com/android/gallery3d/app/GalleryAppImpl.smali")
parent = "Lcom/smartisan/gallery/app/GalleryAppImpl;"
attach = "attachBaseContext(Landroid/content/Context;)V"


def patch(tree):
    disassemble(dex / "classes.dex", tree)
    app = tree / application
    original = app.read_text()
    if f"\n.super {parent}\n" not in original or f" {attach}\n" in original:
        raise ValueError("Unexpected Gallery Application attachment")
    app.write_text(original + f"""
.method protected {attach}
    .registers 2
    invoke-super {{p0, p1}}, {parent}->{attach}
    invoke-static {{p0}}, L{loader};->install(Landroid/content/Context;)V
    return-void
.end method
""")


prepare(source, stock_apk_hash, patch, {str(application)}, artifact, output,
        added={loader + ".smali"}, smali_digest=canonical_smali_digest)
