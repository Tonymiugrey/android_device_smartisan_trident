from pathlib import Path
import sys
p=Path(sys.argv[1])/'com/android/systemui/qs/tiles/PowerSaveTile.smali'
s=p.read_text();a=s.index('.method private isRecording()Z');b=s.index('.end method',a)
assert '"screen_recorder_status"' in s[a:b] and 'Settings$Global;->getInt(' in s[a:b]
s=s[:a]+'''.method private isRecording()Z
    .registers 2
    iget-object v0, p0, Lcom/android/systemui/qs/tiles/PowerSaveTile;->mContext:Landroid/content/Context;
    invoke-static {v0}, Lcom/smartisanos/r1/featurephone/FeaturePhoneRecordGate;->shouldHold(Landroid/content/Context;)Z
    move-result v0
    return v0
'''+s[b:];p.write_text(s)
helper='Lcom/smartisanos/r1/featurephone/FeaturePhoneRecordGate;'
cls='Lcom/android/systemui/statusbar/policy/PowerSaveController;'
tile='Lcom/android/systemui/qs/tiles/PowerSaveTile;'
def once(s,a,b):
 assert s.count(a)==1,(a,s.count(a))
 return s.replace(a,b)
orig='    invoke-virtual {v2}, Lcom/android/systemui/global/dialogs/PowerSaveDialog;->show()V'
p.write_text(once(p.read_text(),orig,'    invoke-static {v2}, '+helper+'->shown(Ljava/lang/Object;)V\n\n'+orig))
cb=p.with_name('PowerSaveTile$2.smali');s=cb.read_text()
anchor='    if-ne v1, v2, :cond_1f'
s=once(s,anchor,'''    if-eq v1, v2, :r1_normal_battery_saver
    const/4 v2, 0x2
    if-ne v1, v2, :cond_1f
    invoke-static {v0}, '''+tile+'''->-get0(Lcom/android/systemui/qs/tiles/PowerSaveTile;)Landroid/content/Context;
    move-result-object v0
    invoke-static {v0, p1}, '''+helper+'''->takeOwnerIfIdle(Landroid/content/Context;Ljava/lang/Object;)I
    move-result v2
    if-ltz v2, :cond_1f
    invoke-static {v0}, '''+cls+'''->getInstance(Landroid/content/Context;)Lcom/android/systemui/statusbar/policy/PowerSaveController;
    move-result-object v0
    invoke-virtual {v0, v2}, '''+cls+'''->r1SubmitFeaturePhoneForOwner(I)V
    return-void
    :r1_normal_battery_saver''')
cb.write_text(s)
close=p.with_name('PowerSaveTile$4.smali');s=close.read_text()
a=s.index('.method public onDismiss');b=s.index('.prologue',a)+len('.prologue')
close.write_text(s[:b]+'\n    invoke-static {p1}, '+helper+'->dismissed(Ljava/lang/Object;)V\n'+s[b:])
controller=Path(sys.argv[1])/'com/android/systemui/statusbar/policy/PowerSaveController.smali';s=controller.read_text()
s=once(s,'.method public setFeaturePhoneMode(Z)V','''.method public final r1SubmitFeaturePhoneForOwner(I)V
    .registers 4
    iget-object v0, p0, '''+cls+'''->mContext:Landroid/content/Context;
    invoke-static {v0,p1}, '''+helper+'''->canEnterForOwner(Landroid/content/Context;I)Z
    move-result v0
    if-eqz v0, :r1_do_not_enter
    # No backend in this candidate. Do not replace the ordinary unattested setter.
    const-string v0, "R1PowerSave"
    const-string v1, "SOS ultra power mode backend is unavailable"
    invoke-static {v0,v1}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;)I
    :r1_do_not_enter
    return-void
.end method

.method public setFeaturePhoneMode(Z)V''')
controller.write_text(s)
# Invalidate even an owner->secondary->owner round trip while the same object remains onscreen.
base=Path(sys.argv[1])/'com/android/systemui/qs/QSTile.smali';assert '.method protected handleUserSwitch(I)V' in base.read_text()
s=p.read_text();assert '.method protected handleUserSwitch(I)V' not in s
p.write_text(s+'''
.method protected handleUserSwitch(I)V
    .registers 2
    invoke-static {}, '''+helper+'''->userSwitched()V
    invoke-super {p0,p1}, Lcom/android/systemui/qs/QSTile;->handleUserSwitch(I)V
    return-void
.end method
''')
