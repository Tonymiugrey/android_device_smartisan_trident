"""Recover exact stock executable and resources for offline review. Never deploy."""
from pathlib import Path
from hashlib import sha256
import zipfile,subprocess,tempfile
import os
base=Path(os.environ['SMARTISAN_ROOT'])
folder=base/'sources/references/roms/trident-7.2.0.3/filesystem/system/system/priv-app/PowerSavingLauncher'
apk=folder/'PowerSavingLauncher.apk'; vdex=folder/'oat/arm64/PowerSavingLauncher.vdex'
def guard(p,d):
    if sha256(p.read_bytes()).hexdigest()!=d: raise ValueError(str(p))
guard(apk,'c4b8227d5583ef0d82104dca81aabce5d9c76fd5a3628d1dccab6997104dca57')
guard(vdex,'3e514a65d63ea9866d0df2d5363b99bb83811724f6c006e8669727a4fdb4fb3e')
out=Path(__file__).resolve().parent/'PowerSavingLauncher-OFFLINE-UNSIGNED.apk'
with tempfile.TemporaryDirectory() as td:
    subprocess.run([base/'sources/references/tools/vdexExtractor/bin/vdexExtractor','-i',vdex,'-o',td],check=True)
    dex=Path(td)/'PowerSavingLauncher_classes.dex'
    guard(dex,'f13ed8f6d7a050f64ca3aec52f0db4fea695213630f7187c98cb8516c20f106a')
    with zipfile.ZipFile(apk) as src, zipfile.ZipFile(out,'w') as dst:
        for i in src.infolist():
            if not i.filename.startswith('META-INF/'):
                dst.writestr(i,src.read(i))
        dst.writestr(zipfile.ZipInfo('classes.dex'),dex.read_bytes())
with zipfile.ZipFile(apk) as src, zipfile.ZipFile(out) as dst:
    assert dst.testzip() is None
    for name in src.namelist():
        if not name.startswith('META-INF/'): assert src.read(name)==dst.read(name)
print('resource and executable verification passed:',out)
