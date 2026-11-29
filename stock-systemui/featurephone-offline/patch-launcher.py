from pathlib import Path
import re
p=Path('smali/com/smartisanos/powersaving/launcher/Launcher.smali')
s=p.read_text()
route='Lcom/smartisanos/powersaving/launcher/FeaturePhoneRoutes;'
for role,num in [('MMS','0x0'),('PHONE','0x1')]:
    base='Lcom/smartisanos/powersaving/launcher/SystemPreInstallApps;->'+role+':Lcom/smartisanos/powersaving/launcher/SystemPreInstallApps$APP;'
    find='sget-object v0, '+base+'\n\n    invoke-direct {p0, v0}, Lcom/smartisanos/powersaving/launcher/Launcher;->startApp(Lcom/smartisanos/powersaving/launcher/SystemPreInstallApps$APP;)V'
    assert s.count(find)==1
    s=s.replace(find,'const/4 v0, '+num+'\n\n    invoke-static {p0, v0}, '+route+'->launch(Landroid/app/Activity;Z)V')
    find='sget-object v1, '+base+'\n\n    iget-object v1, v1, Lcom/smartisanos/powersaving/launcher/SystemPreInstallApps$APP;->pkg:Ljava/lang/String;'
    assert s.count(find)==1
    s=s.replace(find,'const/4 v1, '+num+'\n\n    invoke-static {p0, v1}, '+route+'->owner(Landroid/content/Context;Z)Ljava/lang/String;\n\n    move-result-object v1')
p.write_text(s)
# Stock OEM framework direct disassembly: SettingsSmt getter literally returns this key.
s=p.read_text()
key='invoke-static {}, Lsmartisanos/api/SettingsSmt;->get_LAUNCHER_HIDE_BADGE()Ljava/lang/String;\n\n    move-result-object v3'
assert s.count(key)==1
s=s.replace(key,'const-string/jumbo v3, "launcher_hide_badge"')
# Keep original title setup, calling the OEM helper if installed. When absent,
# stock 68.0 is a hard pixel cap not 68sp; preserve a smaller title without growing it.
start=s.index('    invoke-static {}, Lsmartisanos/api/TextViewSmt;->getInstance()')
end=s.index('    .line 252',start)
original=s[start:end]
s=s[:start]+'''    :try_title_cap
'''+original+'''    :end_title_cap
    .catch Ljava/lang/NoClassDefFoundError; {:try_title_cap .. :end_title_cap} :stock_title_api_absent
    .catch Ljava/lang/NoSuchMethodError; {:try_title_cap .. :end_title_cap} :stock_title_api_absent
    goto :title_cap_done

    :stock_title_api_absent
    move-exception v0
    iget-object v1, p0, Lcom/smartisanos/powersaving/launcher/Launcher;->titleText:Landroid/widget/TextView;
    invoke-virtual {v1}, Landroid/widget/TextView;->getTextSize()F
    move-result v0
    const/high16 v2, 0x42880000
    cmpl-float v0, v0, v2
    if-lez v0, :title_cap_done
    const/4 v0, 0x0
    invoke-virtual {v1, v0, v2}, Landroid/widget/TextView;->setTextSize(IF)V
    :title_cap_done
'''+s[end:]
# Stock SidebarUtils implementation does nothing if no sidebar is published. Optional
# OneStep integration must run the original helper when available, never emulate a binder.
key='    invoke-static {}, Lsmartisanos/util/SidebarUtils;->requestExitSidebarMode()V'
assert s.count(key)==1
s=s.replace(key,'''    :try_sidebar
'''+key+'''
    :end_sidebar
    .catch Ljava/lang/NoClassDefFoundError; {:try_sidebar .. :end_sidebar} :sidebar_api_absent
    .catch Ljava/lang/NoSuchMethodError; {:try_sidebar .. :end_sidebar} :sidebar_api_absent
    goto :sidebar_done
    :sidebar_api_absent
    move-exception v3
    :sidebar_done''')
p.write_text(s)
