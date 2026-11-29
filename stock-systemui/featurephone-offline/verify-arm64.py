"""Isolated launcher preflight on exact matched 44 Android 15 boot jars; PCL[].
Not a claim about legacy injected shared libraries or an installed launcher."""
from pathlib import Path
from collections import Counter
import csv, hashlib, os, re, shlex, subprocess, sys
root=Path(os.environ["SMARTISAN_ROOT"]).resolve()
out=Path(sys.argv[1]).resolve()
ref=root/'tmp/r1-shipped-threefix.AHqnQFLv/joint-final/art.log'
args=shlex.split(ref.open().readline().split('dex2oat.cc:3167 ')[1])
plan=root/'tmp/r1-independent-qa-20261123/joint-v3-5e4a/loader-plan.tsv'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(plan)=='72c5c516bd3507d2822e3c464bc2e36e141222e588bc815de5e1ee2022cf2dba'
rows=list(csv.DictReader(plan.open(),delimiter='\t'))
boot=next(x for x in args if x.startswith('-Xbootclasspath:'))
bc=list(map(Path,boot.split(':')[1:])); assert len(bc)==44 and len(rows)==48
assert all(sha(p)==r['sha256'] for p,r in zip(bc, rows))
head=root/'tmp/r1-8734-overlimit-offline.04jIF5AY'
f=Path((head/'framework-native.path').read_text().strip())
assert sha(f)=='b34dceb66b7793f4153c6d76e38d23e675c5f6c961e7818f2e544f483fcdc6fb'
assert sum(p.name=='framework.jar' for p in bc)==1
boot2='-Xbootclasspath:'+':'.join(str(f if p.name=='framework.jar' else p) for p in bc)
rt=Path(next(x.split('=',1)[1] for x in args if x.startswith('--android-root=')))
assert '--abort-on-hard-verifier-error' in args and '--instruction-set=arm64' in args
prev=None
for name in ('PowerSavingLauncher-OFFLINE-UNSIGNED.apk','PowerSavingLauncher-A15-routes-offline-unsigned.apk'):
  w=out/(name+'.art');w.mkdir(exist_ok=False)
  a=[boot2 if x==boot else '--class-loader-context=PCL[]' if x.startswith('--class-loader-context=') else '--dex-file='+str(out/name) if x.startswith('--dex-file=') else '--oat-file='+str(w/'review.odex') if x.startswith('--oat-file=') else x for x in args]
  env=dict(os.environ,ANDROID_ROOT=str(rt),ANDROID_DATA=str(w),TMPDIR=str(w),ANDROID_TZDATA_ROOT=str(rt/'com.android.tzdata'),ANDROID_I18N_ROOT=str(rt/'com.android.i18n'),LD_LIBRARY_PATH=str(rt/'lib64'))
  log=w/'art.log'
  with log.open('x') as dest: p=subprocess.run(['taskset','-c','4','nice','-n','15']+a,env=env,stdout=dest,stderr=subprocess.STDOUT)
  rows=Counter(s.partition('Soft verification failures in ')[2].strip() for s in log.read_text().splitlines() if 'Soft verification failures in ' in s)
  print(name,'sha',sha(out/name),'exit',p.returncode,'soft',sum(rows.values()),flush=True)
  assert p.returncode==0
  if prev is not None:
    print('new',dict(rows-prev),'removed',dict(prev-rows)); assert not rows-prev
  prev=rows
