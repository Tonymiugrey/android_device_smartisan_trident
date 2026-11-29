from pathlib import Path
import sys
from zipfile import ZipFile
p=Path('readback/com/android/systemui')
def read(q):return (p/q).read_text()
def meth(q,m):return read(q).split('.method '+m,1)[1].split('.end method',1)[0]
q='statusbar/CommandQueue.smali'
add=meth(q,'public requestAddTile(')
assert '->getCallingUid()I' in add and '0x3e8' in add and '0x3ed' in add and add.count('->onTileRequest(I)V')==1
assert '->addTile' not in add and 'RemoteException' in add
assert '->' not in meth(q,'public cancelRequestAddTile(')
listen=meth(q,'public requestTileServiceListeningState(')
assert '->getCallingUid()I' in listen and '0x3e8' in listen and '->getCurrentUser()I' in listen
assert '->obtainMessage(IIILjava/lang/Object;)' in listen and '->sendToTarget()V' in listen
h=read('statusbar/CommandQueue$H.smali')
assert '0x52440000 ->' in h and '->r1RequestQueuedTileListening(Landroid/content/ComponentName;I)V' in h
phone=meth('statusbar/phone/PhoneStatusBar.smali','public r1RequestQueuedTileListening(')
assert '->getHost()' in phone and '->getTileServices()' in phone and '->r1RequestCurrentTileListening(' in phone
t='qs/external/TileServices.smali'
guard=meth(t,'public final r1RequestCurrentTileListening(')
assert '->getUser()I' in guard and '->getCurrentUser()I' in guard
assert guard.count('if-ne')==2 and '->requestListening(' in guard
old=meth(t,'private requestListening(')
assert '->isActiveTile()Z' in old and '->onStartListening()V' in old
persist=meth('statusbar/phone/QSTileHost.smali','public changeTiles(')
assert 'saveCurrentTiles' in persist and 'putString' not in persist
with ZipFile(sys.argv[1]) as a, ZipFile('unaligned.apk','w') as b:
 for i in a.infolist(): b.writestr(i,Path('classes.dex').read_bytes() if i.filename=='classes.dex' else a.read(i))
with ZipFile(sys.argv[1]) as a, ZipFile('unaligned.apk') as b:
 assert a.namelist()==b.namelist() and b.testzip() is None
 assert all(a.read(n)==b.read(n) for n in a.namelist() if n!='classes.dex')
print('PASS status-bar service identity, already-managed active tile and dispatch+commit user pin; placement never falsely succeeds and creates no pending UI; unchanged other zip bytes.')
