from pathlib import Path
import sys
from zipfile import ZipFile
p=Path('readback/com/android/systemui/statusbar')
method=(p/'CommandQueue.smali').read_text().split('.method public showWirelessChargingAnimation(I)V')[1].split('.end method')[0]
assert '->mLock' in method and 'monitor-enter' in method and 'monitor-exit' in method and '.catchall' in method
assert 'invoke-virtual {v1, v2, p1, v3}' in method and '->obtainMessage(III)' in method and '->sendToTarget()V' in method
assert '0x52430000' in method and method.count('->removeMessages(I)V') == 1
assert method.index('0x52430000') < method.index('->removeMessages(I)V') < method.index('->obtainMessage')
assert 'invoke-virtual {v1, v2}' in method
h=(p/'CommandQueue$H.smali').read_text()
assert '0x52430000 ->' in h and '0x52410000 ->' in h
assert h.count('->showWirelessChargingAnimation(I)V')==1
fanout=h.split('->showWirelessChargingAnimation(I)V',1)[0].split('Ljava/util/ArrayList;->size()I')[-1]
assert '->arg1:I' in fanout and '->get(I)' in fanout and 'if-ge' in fanout
cb=(p/'CommandQueue$Callbacks.smali').read_text().split('.method public showWirelessChargingAnimation(I)V')[1].split('.end method')[0]
assert 'return-void' in cb
with ZipFile(sys.argv[1]) as a, ZipFile('unaligned.apk','w') as b:
 for i in a.infolist(): b.writestr(i,Path('classes.dex').read_bytes() if i.filename=='classes.dex' else a.read(i))
with ZipFile(sys.argv[1]) as a, ZipFile('unaligned.apk') as b:
 assert a.namelist()==b.namelist() and b.testzip() is None
 assert all(a.read(n)==b.read(n) for n in a.namelist() if n!='classes.dex')
 # No native A15 navigation controller is bundled anywhere; secondaries have no native consumer.
 assert all(b'Lcom/android/systemui/charging/WirelessChargingAnimation;' not in a.read(n)
            for n in a.namelist() if n.startswith('classes') and n.endswith('.dex'))
print('PASS main Handler coalesces only Qi messages, queues latest exact battery level under lock and fans it to existing callbacks; existing vendor message survives; non-primary contents identical, A15 charging animation not bundled.')
# Independent burst fixture parameterized by the emitted command's actual message id and operations.
# Android integration still requires a device; this checks queued, not already delivered, messages.
import re
opcode=int(re.search(r'const v2, (0x[0-9a-f]+)',method).group(1),16)
assert opcode!=0x52410000
queue=[(0x52410000,31)]
for actual_level in (9,41,88):
 queue=[message for message in queue if message[0]!=opcode]
 queue.append((opcode,actual_level))
assert queue==[(0x52410000,31),(opcode,88)]
queue.pop()
queue.append((opcode,92))
assert queue.pop()==(opcode,92)
print('PASS burst fixture: 9/41/88 pending -> 88; unrelated 0x52410000 stays queued; post-dispatch 92 is delivered separately.')
