"""Compare exactly with the sole current ordinary R1 SystemUI under its same 44+4 classloader."""
from collections import Counter
from pathlib import Path
import hashlib,os,subprocess,sys,shlex
root=Path(os.environ['SMARTISAN_ROOT']); head=root/'tmp/r1-8734-overlimit-offline.04jIF5AY'
w=Path(sys.argv[1]).resolve(); trace=root/'tmp/r1-native-overlimit.8FhK1HMS/pair.path'
log=Path(trace.read_text().strip())/'strict-SystemUI/art.log'
line=next(x for x in log.open() if 'dex2oat.cc:3167 ' in x)
args=shlex.split(line.split('dex2oat.cc:3167 ')[1]); assert '--abort-on-hard-verifier-error' in args
fw=Path((head/'framework-native.path').read_text().strip()); sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(fw)=='b34dceb66b7793f4153c6d76e38d23e675c5f6c961e7818f2e544f483fcdc6fb'
boot=next(x for x in args if x.startswith('-Xbootclasspath:')).split(':')[1:];assert len(boot)==44 and str(fw) in boot
old=Path(next(x.split('=',1)[1] for x in args if x.startswith('--dex-file='))); assert sha(old)=='8734d8c7b9bca5f0f2655c14cb26edde44ac1b0274df2a0bdefc63012673afaa'
rt=Path(next(x.split('=',1)[1] for x in args if x.startswith('--android-root=')))
dest=w/'strict';dest.mkdir()
env=dict(os.environ,ANDROID_ROOT=str(rt),ANDROID_DATA=str(dest),TMPDIR=str(dest),ANDROID_TZDATA_ROOT=str(rt/'com.android.tzdata'),ANDROID_I18N_ROOT=str(rt/'com.android.i18n'),LD_LIBRARY_PATH=str(rt/'lib64'))
app=w/'SystemUI-wireless-charge-REVIEW-ONLY.apk'
args=['--dex-file='+str(app) if s.startswith('--dex-file') else '--oat-file='+str(dest/'review.odex') if s.startswith('--oat-file') else s for s in args]
o=dest/'art.log'
with o.open('x') as f:subprocess.run(['taskset','-c','4','nice','-n','15']+args,env=env,stdout=f,stderr=subprocess.STDOUT,check=True)
def diagnostic(p):return Counter(s.partition('Soft verification failures in ')[2].strip() for s in p.read_text().splitlines() if 'Soft verification failures in ' in s)
a,b=diagnostic(log),diagnostic(o); print('Genuine matched SystemUI ARM64, SHA',sha(app),'baseline',sum(a.values()),'now',sum(b.values()),'new',dict(b-a),'removed',dict(a-b));assert not b-a
