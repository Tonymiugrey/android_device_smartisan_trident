# R2 录屏 Android 15 发行版 DEX 适配

使用 R2 SOS 8.5.3 的 `ScreenRecorderSmartisan.apk`，SHA-256
`84db15083e322f265867de2137d6cfe380b7ddb4cf15d8c84e0fbc49cc5ab71c`。
从原包提取 `classes.dex`，用项目自带 baksmali 的 `d -a 35` 选项解出
Smali。在解包工作副本根目录应用 `r2-a15-release.patch`，再用项目自带
smali 的 `a -a 35` 选项组装。补丁覆盖 39 个原厂类的变更和 85 个新增类，
与固定发行 APK `8743754e…` 读回的全部 2,454 个类逐文件一致。

原厂浮条、倒计时、录制计时和前摄控件分别保留在原厂类内。补丁包含 Android 15
窗口、录屏授权与前台服务、编码、产物保存、前摄权限及资源收尾适配。重放只比较
DEX 实现。APK 清单、原生库 ABI 选择及发行签名由现有发行输入和产品构建承担。

`r2-a15-saved-notification.patch` 在这版上保留原厂的保存通知及图库入口。
录像保存成功后，将已发布的 MediaStore URI 传给原厂 `NotificationUtils`，
点通知时使用不可变 `PendingIntent`，并向原厂图库授予该 URI 的读取权限。
产物由统一构建入口运行 `port_shortcuts_location.py --recorder-saved-notification`
生成，输入为固定的 `Recorder-before-saved-notification.apk`。
发行 APK 声明 `POST_NOTIFICATIONS`。`sos_trident` 为预装录屏配置可撤销的
默认通知权限，录屏授权仍走 Android 15 的 MediaProjection。

录屏声音适配由同一构建入口运行 `recorder-darwin/compat/audio/port-r2-recorder-audio.py`。
它读取固定的 `00778d3f…` APK 和上述原厂 APK，恢复原厂四个设置相关 Activity，
沿用原存储和资源。A15 在原授权会话内采集麦克风或允许捕获的媒体声音，将 AAC
音轨与原视频合并后再发布到 MediaStore。无声选项仍沿用已有 AVC 写入路径。
新版 APK 在构建的 `artifacts/` 生成，由 SOS 产品构建签名。
