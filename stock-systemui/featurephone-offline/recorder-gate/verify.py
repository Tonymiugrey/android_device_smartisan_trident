from zipfile import ZipFile
from pathlib import Path
import sys
s=next(Path('readback').rglob('PowerSaveTile.smali')).read_text()
row=s[s.index('.method private isRecording()Z'):].split('.end method')[0];assert 'FeaturePhoneRecordGate;->shouldHold' in row and 'screen_recorder_status' not in row
assert '->isRecording()Z' in s and '->setFeaturePhoneDisable(' in s
off=next(Path('readback').rglob('PowerSaveDialog.smali')).read_text().split('.method public setFeaturePhoneDisable',1)[1].split('.end method')[0]
assert 'const/4 v1, 0x1' in off and '->mFeaturePhoneDisabled:Z' in off
off=next(Path('readback').rglob('PowerSaveController.smali')).read_text().split('.method public setFeaturePhoneMode',1)[1].split('.end method')[0];assert 'unavailable' in off
src=next(Path('readback').rglob('FeaturePhoneRecordGate$1.smali')).read_text()
assert '->getActiveProjectionInfo()' in src and '->getUserHandle()' in src and '->getPackageName()' in src
with ZipFile(sys.argv[1]) as a, ZipFile('unaligned.apk','w') as b:
 for i in a.infolist(): b.writestr(i,Path('classes.dex').read_bytes() if i.filename=='classes.dex' else a.read(i))
with ZipFile(sys.argv[1]) as a, ZipFile('unaligned.apk') as b:
 assert a.namelist()==b.namelist() and b.testzip() is None
 assert all(a.read(n)==b.read(n) for n in a.namelist() if n!='classes.dex')
print('PASS native tile consumer + matched typed source readback; master feature gates still disabled, all other zip entries byte-identical.')
cb=next(Path('readback').rglob('PowerSaveTile$2.smali')).read_text().split('.method public onClick',1)[1]
assert cb.index('->getMode()I')<cb.index('->takeOwnerIfIdle(')<cb.index('->r1SubmitFeaturePhoneForOwner(')
assert cb.count('->setPowerSaveMode(IZ)V')==1 and 'if-ne p1, v1' in cb and 'if-ltz v2' in cb
assert '->shown(Ljava/lang/Object;)V' in s and '->dismissed(Ljava/lang/Object;)V' in next(Path('readback').rglob('PowerSaveTile$4.smali')).read_text()
cm=next(Path('readback').rglob('PowerSaveController.smali')).read_text().split('.method public final r1SubmitFeaturePhoneForOwner',1)[1].split('.end method')[0]
assert '->canEnterForOwner' in cm and 'backend is unavailable' in cm and '->setFeaturePhoneMode' not in cm
print('PASS positive button re-samples state against actual shown dialog/owner, controller endpoint checks again, disabled backend never invoked.')
sw=s.split('.method protected handleUserSwitch(I)V',1)[1].split('.end method')[0]
assert sw.index('->userSwitched()V')<sw.index('Lcom/android/systemui/qs/QSTile;->handleUserSwitch(I)V')
print('PASS real tile user-switch invalidates old popup even if original owner returns; inherited refresh retained.')
