from pathlib import Path
import sys
d=Path(sys.argv[1])/'com/android/systemui/statusbar'
q,h,c=[d/x for x in ('CommandQueue.smali','CommandQueue$H.smali','CommandQueue$Callbacks.smali')]
base=q.read_text(); handler=h.read_text(); cb=c.read_text()
key='0x52430000'
assert all(key not in s and 'showWirelessChargingAnimation(I)V' not in s for s in (base,handler,cb))
with q.open('a') as f:f.write('''
.method public showWirelessChargingAnimation(I)V
    .registers 6
    iget-object v0, p0, Lcom/android/systemui/statusbar/CommandQueue;->mLock:Ljava/lang/Object;
    monitor-enter v0
    :try_start_r1084
    iget-object v1, p0, Lcom/android/systemui/statusbar/CommandQueue;->mHandler:Landroid/os/Handler;
    const v2, 0x52430000
    invoke-virtual {v1, v2}, Landroid/os/Handler;->removeMessages(I)V
    const/4 v3, 0x0
    invoke-virtual {v1, v2, p1, v3}, Landroid/os/Handler;->obtainMessage(III)Landroid/os/Message;
    move-result-object v1
    invoke-virtual {v1}, Landroid/os/Message;->sendToTarget()V
    monitor-exit v0
    :try_end_r1084
    .catchall {:try_start_r1084 .. :try_end_r1084} :catch_r1084
    return-void
    :catch_r1084
    move-exception v1
    monitor-exit v0
    throw v1
.end method
''')
with c.open('a') as f:f.write('''
.method public showWirelessChargingAnimation(I)V
    .registers 2
    return-void
.end method
''')
needle='    :sswitch_data_6c6\n'
assert handler.count(needle)==1
body='''
    :sswitch_r1_qi_charge
    const-string v0, "R1WirelessCharging"
    const-string v1, "No donor Qi animation consumer in this SystemUI"
    invoke-static {v0, v1}, Landroid/util/Log;->d(Ljava/lang/String;Ljava/lang/String;)I
    iget-object v0, p0, Lcom/android/systemui/statusbar/CommandQueue$H;->this$0:Lcom/android/systemui/statusbar/CommandQueue;
    invoke-static {v0}, Lcom/android/systemui/statusbar/CommandQueue;->-get0(Lcom/android/systemui/statusbar/CommandQueue;)Ljava/util/ArrayList;
    move-result-object v0
    const/4 v1, 0x0
    :r1_qi_loop
    invoke-virtual {v0}, Ljava/util/ArrayList;->size()I
    move-result v2
    if-ge v1, v2, :r1_qi_done
    invoke-virtual {v0, v1}, Ljava/util/ArrayList;->get(I)Ljava/lang/Object;
    move-result-object v2
    check-cast v2, Lcom/android/systemui/statusbar/CommandQueue$Callbacks;
    iget v3, p1, Landroid/os/Message;->arg1:I
    invoke-interface {v2, v3}, Lcom/android/systemui/statusbar/CommandQueue$Callbacks;->showWirelessChargingAnimation(I)V
    add-int/lit8 v1, v1, 0x1
    goto :r1_qi_loop
    :r1_qi_done
    return-void

'''
assert '-get0(Lcom/android/systemui/statusbar/CommandQueue;)Ljava/util/ArrayList;' in handler
assert handler.count('        0x52410000 ->')==1
handler=handler.replace(needle,body+needle).replace('    .end sparse-switch','        0x52430000 -> :sswitch_r1_qi_charge\n    .end sparse-switch',1)
h.write_text(handler)
