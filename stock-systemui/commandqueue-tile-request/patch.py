from pathlib import Path
import sys
d=Path(sys.argv[1])/'com/android/systemui/statusbar'
q,h,c=[d/x for x in ('CommandQueue.smali','CommandQueue$H.smali','CommandQueue$Callbacks.smali')]
base=q.read_text(); handler=h.read_text(); cb=c.read_text()
key='0x52440000'
assert all(key not in s and 'requestTileServiceListeningState(Landroid/content/ComponentName;)V' not in s for s in (base,handler,cb))
with q.open('a') as f:f.write('''
.method public requestTileServiceListeningState(Landroid/content/ComponentName;)V
    .registers 8
    invoke-static {}, Landroid/os/Binder;->getCallingUid()I
    move-result v0
    const/16 v1, 0x3e8
    if-ne v0, v1, :ignore_r1083
    if-eqz p1, :ignore_r1083
    invoke-static {}, Landroid/app/ActivityManager;->getCurrentUser()I
    move-result v3
    if-ltz v3, :ignore_r1083
    iget-object v0, p0, Lcom/android/systemui/statusbar/CommandQueue;->mLock:Ljava/lang/Object;
    monitor-enter v0
    :try_start_r1083
    iget-object v1, p0, Lcom/android/systemui/statusbar/CommandQueue;->mHandler:Landroid/os/Handler;
    const v2, 0x52440000

    const/4 v4, 0x0
    invoke-virtual {v1, v2, v3, v4, p1}, Landroid/os/Handler;->obtainMessage(IIILjava/lang/Object;)Landroid/os/Message;
    move-result-object v1
    invoke-virtual {v1}, Landroid/os/Message;->sendToTarget()V
    monitor-exit v0
    :try_end_r1083
    .catchall {:try_start_r1083 .. :try_end_r1083} :catch_r1083
    return-void
    :catch_r1083
    move-exception v1
    monitor-exit v0
    throw v1
    :ignore_r1083
    return-void
.end method
''')
with c.open('a') as f:f.write('''
.method public r1RequestQueuedTileListening(Landroid/content/ComponentName;I)V
    .registers 3
    return-void
.end method
''')
needle='    :sswitch_data_6c6\n'
assert handler.count(needle)==1
body='''
    :sswitch_r1_tile_listen
    iget-object v0, p0, Lcom/android/systemui/statusbar/CommandQueue$H;->this$0:Lcom/android/systemui/statusbar/CommandQueue;
    invoke-static {v0}, Lcom/android/systemui/statusbar/CommandQueue;->-get0(Lcom/android/systemui/statusbar/CommandQueue;)Ljava/util/ArrayList;
    move-result-object v0
    const/4 v1, 0x0
    :r1_ready_loop
    invoke-virtual {v0}, Ljava/util/ArrayList;->size()I
    move-result v2
    if-ge v1, v2, :r1_ready_done
    invoke-virtual {v0, v1}, Ljava/util/ArrayList;->get(I)Ljava/lang/Object;
    move-result-object v2
    check-cast v2, Lcom/android/systemui/statusbar/CommandQueue$Callbacks;
    iget-object v3, p1, Landroid/os/Message;->obj:Ljava/lang/Object;
    check-cast v3, Landroid/content/ComponentName;
    iget v4, p1, Landroid/os/Message;->arg1:I
    invoke-interface {v2, v3, v4}, Lcom/android/systemui/statusbar/CommandQueue$Callbacks;->r1RequestQueuedTileListening(Landroid/content/ComponentName;I)V
    add-int/lit8 v1, v1, 0x1
    goto :r1_ready_loop
    :r1_ready_done
    return-void

'''
assert '-get0(Lcom/android/systemui/statusbar/CommandQueue;)Ljava/util/ArrayList;' in handler
assert handler.count('        0x52410000 ->')==1
handler=handler.replace(needle,body+needle).replace('    .end sparse-switch','        0x52440000 -> :sswitch_r1_tile_listen\n    .end sparse-switch',1)
h.write_text(handler)
with q.open('a') as f:f.write('''
.method public requestAddTile(ILandroid/content/ComponentName;Ljava/lang/CharSequence;Ljava/lang/CharSequence;Landroid/graphics/drawable/Icon;Lcom/android/internal/statusbar/IAddTileResultCallback;)V
    .registers 10
    invoke-static {}, Landroid/os/Binder;->getCallingUid()I
    move-result v0
    const/16 v1, 0x3e8
    if-ne v0, v1, :done_r1083_add
    if-eqz p6, :done_r1083_add
    # The actual R1 host has no durable add operation. This is not a user denial.
    :try_start_r1083_add
    const/16 v0, 0x3ed
    invoke-interface {p6, v0}, Lcom/android/internal/statusbar/IAddTileResultCallback;->onTileRequest(I)V
    :try_end_r1083_add
    .catch Landroid/os/RemoteException; {:try_start_r1083_add .. :try_end_r1083_add} :catch_r1083_add
    goto :done_r1083_add
    :catch_r1083_add
    move-exception v0
    const-string v1, "R1TileRequest"
    const-string v2, "Tile result callback disconnected"
    invoke-static {v1, v2}, Landroid/util/Log;->d(Ljava/lang/String;Ljava/lang/String;)I
    :done_r1083_add
    return-void
.end method

.method public cancelRequestAddTile(Ljava/lang/String;)V
    .registers 2
    # No pending UI/result is created by the explicit rejection path.
    return-void
.end method
''')
phone=d/'phone/PhoneStatusBar.smali'
with phone.open('a') as f:f.write('''
.method public r1RequestQueuedTileListening(Landroid/content/ComponentName;I)V
    .registers 5
    if-eqz p1, :done_r1list
    iget-object v0, p0, Lcom/android/systemui/statusbar/phone/PhoneStatusBar;->mQSPanel:Lcom/android/systemui/qs/QSPanel;
    if-eqz v0, :done_r1list
    invoke-virtual {v0}, Lcom/android/systemui/qs/QSPanel;->getHost()Lcom/android/systemui/statusbar/phone/QSTileHost;
    move-result-object v0
    if-eqz v0, :done_r1list
    invoke-virtual {v0}, Lcom/android/systemui/statusbar/phone/QSTileHost;->getTileServices()Lcom/android/systemui/qs/external/TileServices;
    move-result-object v0
    if-eqz v0, :done_r1list
    invoke-virtual {v0, p1, p2}, Lcom/android/systemui/qs/external/TileServices;->r1RequestCurrentTileListening(Landroid/content/ComponentName;I)V
    :done_r1list
    return-void
.end method
''')
tile=d.parent/'qs/external/TileServices.smali'
with tile.open('a') as f:f.write('''
.method public final r1RequestCurrentTileListening(Landroid/content/ComponentName;I)V
    .registers 7
    iget-object v0, p0, Lcom/android/systemui/qs/external/TileServices;->mServices:Landroid/util/ArrayMap;
    monitor-enter v0
    :try_start_r1list
    invoke-direct {p0, p1}, Lcom/android/systemui/qs/external/TileServices;->getTileForComponent(Landroid/content/ComponentName;)Lcom/android/systemui/qs/external/CustomTile;
    move-result-object v1
    if-eqz v1, :release_r1list
    invoke-virtual {v1}, Lcom/android/systemui/qs/external/CustomTile;->getUser()I
    move-result v2
    invoke-static {}, Landroid/app/ActivityManager;->getCurrentUser()I
    move-result v3
    if-ne v2, v3, :release_r1list
    if-ne p2, v3, :release_r1list
    invoke-virtual {v0, v1}, Landroid/util/ArrayMap;->get(Ljava/lang/Object;)Ljava/lang/Object;
    move-result-object v3
    if-eqz v3, :release_r1list
    # Existing requestListening independently limits this to active-managed tiles.
    invoke-direct {p0, p1}, Lcom/android/systemui/qs/external/TileServices;->requestListening(Landroid/content/ComponentName;)V
    :release_r1list
    monitor-exit v0
    :try_end_r1list
    .catchall {:try_start_r1list .. :try_end_r1list} :catch_r1list
    return-void
    :catch_r1list
    move-exception v1
    monitor-exit v0
    instance-of v2, v1, Ljava/lang/RuntimeException;
    if-eqz v2, :throw_r1list
    const-string v2, "R1TileRequest"
    const-string v3, "Managed tile listener unavailable"
    invoke-static {v2, v3}, Landroid/util/Log;->d(Ljava/lang/String;Ljava/lang/String;)I
    return-void
    :throw_r1list
    throw v1
.end method
''')
