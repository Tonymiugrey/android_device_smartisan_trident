from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
src='PowerSavingLauncher-OFFLINE-UNSIGNED.apk'; out='PowerSavingLauncher-A15-routes-offline-unsigned.apk'
def digest(b):return sha256(b).hexdigest()
assert digest(Path('original.dex').read_bytes())=='f13ed8f6d7a050f64ca3aec52f0db4fea695213630f7187c98cb8516c20f106a'
with ZipFile(src) as s,ZipFile(out,'w') as d:
    for i in s.infolist():d.writestr(i,Path('updated.dex').read_bytes() if i.filename=='classes.dex' else s.read(i))
with ZipFile(src) as s,ZipFile(out) as d:
    assert s.namelist()==d.namelist() and d.testzip() is None and all(s.read(k)==d.read(k) for k in s.namelist() if k!='classes.dex')
p=next(Path('checked').rglob('Launcher.smali')).read_text()
click=p[p.index('.method public onClick'):].split('.end method')[0]
assert click.count('FeaturePhoneRoutes;->launch')==2 and '->startApp(' not in click and 'showConfirmDialog' in click
assert 'PowerManager;->setFeaturePhoneMode' in p and 'PowerManager;->isFeaturePhoneMode' in p
for field,side in [('mPhoneIconView','0x1'),('mMmsIconView','0x0')]:
    block=click[click.index('->'+field):].split('return-void')[0]
    assert 'const/4 v0, '+side in block and '->launch(Landroid/app/Activity;Z)V' in block
print('PASS stock actual two icon -> intended route and original exit confirmation; full zip resources unchanged.')
