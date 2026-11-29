from pathlib import Path
import sys
from zipfile import ZipFile
p=Path('readback/com/android/systemui/statusbar')
method=(p/'CommandQueue.smali').read_text().split('.method public onDisplayReady(I)V')[1].split('.end method')[0]
assert '->mLock' in method and 'monitor-enter' in method and 'monitor-exit' in method and '.catchall' in method
assert 'invoke-virtual {v1, v2, p1, v3}' in method and '->obtainMessage(III)' in method and '->sendToTarget()V' in method
assert '0x52420000' in method and 'removeMessages' not in method
h=(p/'CommandQueue$H.smali').read_text()
assert '0x52420000 ->' in h and '0x52410000 ->' in h
assert h.count('->onDisplayReady(I)V')==1
fanout=h.split('->onDisplayReady(I)V',1)[0].split('Ljava/util/ArrayList;->size()I')[-1]
assert '->arg1:I' in fanout and '->get(I)' in fanout and 'if-ge' in fanout
cb=(p/'CommandQueue$Callbacks.smali').read_text().split('.method public onDisplayReady(I)V')[1].split('.end method')[0]
assert 'return-void' in cb
with ZipFile(sys.argv[1]) as a, ZipFile('unaligned.apk','w') as b:
 for i in a.infolist(): b.writestr(i,Path('classes.dex').read_bytes() if i.filename=='classes.dex' else a.read(i))
with ZipFile(sys.argv[1]) as a, ZipFile('unaligned.apk') as b:
 assert a.namelist()==b.namelist() and b.testzip() is None
 assert all(a.read(n)==b.read(n) for n in a.namelist() if n!='classes.dex')
 # No native A15 navigation controller is bundled anywhere; secondaries have no native consumer.
 assert all(b'Lcom/android/systemui/navigationbar/NavigationBarControllerImpl;' not in a.read(n)
            for n in a.namelist() if n.startswith('classes') and n.endswith('.dex'))
print('PASS main Handler queues each exact display ID under lock and fans it to existing callbacks; existing vendor message survives; non-primary contents identical, native navigation controller not bundled.')
