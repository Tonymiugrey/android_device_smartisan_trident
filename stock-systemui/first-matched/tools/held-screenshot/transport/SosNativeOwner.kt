package com.android.systemui.screenshot.r1port

import android.app.ActivityManager
import android.app.ActivityTaskManager
import android.app.WindowConfiguration
import android.content.*
import android.graphics.*
import android.hardware.display.DisplayManager
import android.os.*
import android.view.*
import android.window.ScreenCapture
import com.android.internal.util.ScreenshotRequest
import com.android.systemui.screenshot.r1port.a15.data.model.*
import com.android.systemui.screenshot.r1port.a15.data.repository.ProfileTypeRepository
import com.android.systemui.screenshot.r1port.a15.policy.*

/** No app-supplied owner for display captures. Input has already crossed protected system ingress. */
internal object SosNativeOwner {
  data class Plan(val owner: UserHandle,val task:Int,val isolate:Boolean,val bounds:Rect?,val top:ComponentName?)
  private const val DISPLAY=Display.DEFAULT_DISPLAY
  private fun onlyDefault(c:Context) {
    val displays=c.getSystemService(DisplayManager::class.java)!!.displays
    check(displays.size==1 && displays[0].displayId==DISPLAY) { "multiple/alternate displays require per-display controller" }
  }
  private fun plan(c:Context,fg:Int):Plan{
    onlyDefault(c)
    val roots=ActivityTaskManager.getService().getAllRootTaskInfosOnDisplay(DISPLAY)
    val shade=c.contentResolver.call(SosShadeState.URI,"get",null,null)?:error("no shade state")
    check(shade.containsKey("expanded"))
    val expanded=shade.getBoolean("expanded")
    val state=DisplayContentModel(DISPLAY,SystemUiState(expanded),roots)
    val users=c.getSystemService(UserManager::class.java)!!
    val profiles=ProfileTypeRepository { id ->
      when(users.getUserInfo(id)?.userType?:error("unknown owner")){
        UserManager.USER_TYPE_PROFILE_MANAGED->ProfileType.WORK
        UserManager.USER_TYPE_PROFILE_PRIVATE->ProfileType.PRIVATE
        UserManager.USER_TYPE_PROFILE_CLONE->ProfileType.CLONE
        UserManager.USER_TYPE_PROFILE_COMMUNAL->ProfileType.COMMUNAL
        else->ProfileType.NONE
      }
    }
    for(p in listOf(WorkProfilePolicy(profiles,c),PrivateProfilePolicy(profiles))){
      val match=p.check(state) as? CapturePolicy.PolicyResult.Matched?:continue
      val v=match.parameters
      return when(val cap=v.type){
        is CaptureType.IsolatedTask -> Plan(v.owner,cap.taskId,true,cap.taskBounds,v.component)
        is CaptureType.FullScreen -> Plan(v.owner,-1,false,null,v.component)
      }
    }
    val top=if(expanded)null else roots.firstOrNull{ it.windowingMode!=WindowConfiguration.WINDOWING_MODE_PINNED && it.isVisible && it.isRunning && it.numActivities>0 && it.topActivity!=null && it.childTaskIds.isNotEmpty() }
    return Plan(UserHandle.of(fg),top?.taskId?:-1,false,null,top?.topActivity)
  }
  data class Captured(val ownerContext:Context,val fg:Int,val display:Int,val task:Int,val bounds:Rect,val target:String?,val pixels:Bitmap)
  @JvmStatic fun capture(c:Context,r:ScreenshotRequest):Captured{
    val fg=ActivityManager.getCurrentUser()
    check(r.displayId==Display.INVALID_DISPLAY||r.displayId==DISPLAY)
    check(fg>=0 && c.userId==fg && SosCaptureSession.allowed(c,fg,UserHandle.of(fg)))
    onlyDefault(c)
    val given=r.type==WindowManager.TAKE_SCREENSHOT_PROVIDED_IMAGE
    check(given || r.type==WindowManager.TAKE_SCREENSHOT_FULLSCREEN || r.type==WindowManager.TAKE_SCREENSHOT_SELECTED_REGION)
    val p=if(given){
      check(r.userId>=0)
      // Nonzero content insets need an owner-aware source crop; never misrepresent them.
      check(r.insets==null || r.insets==Insets.NONE)
      Plan(UserHandle.of(r.userId),-1,false,r.boundsInScreen,r.topComponent)
    }else plan(c,fg)
    // This narrow original UI can only render current-owner pixels from default display.
    check(!given && !p.isolate && p.owner.identifier==fg)
    val owner=c.createContextAsUser(p.owner,0)
    check(SosCaptureSession.allowed(owner,fg,p.owner))
    val bmp:Bitmap=if(given) requireNotNull(r.bitmap) else if(p.isolate){
      val s=ActivityTaskManager.getService().takeTaskSnapshot(p.task,false)?:error("no task snapshot")
      val h=s.hardwareBuffer?:error("no buffer")
      try{requireNotNull(Bitmap.wrapHardwareBuffer(h,s.colorSpace))}finally{h.close()}
    }else{
      val cb=ScreenCapture.createSyncCaptureListener()
      WindowManagerGlobal.getWindowManagerService()!!.captureDisplay(DISPLAY,ScreenCapture.CaptureArgs.Builder().build(),cb)
      val result=cb.buffer?:error("failed display capture")
      try{check(!result.containsSecureLayers());requireNotNull(result.asBitmap())}finally{result.hardwareBuffer?.close()}
    }
    check(bmp.width.toLong()*bmp.height in 1..16777216L)
    val safe=requireNotNull(bmp.copy(Bitmap.Config.ARGB_8888,false))
    try{
      check(SosCaptureSession.allowed(owner,fg,p.owner))
      onlyDefault(c)
      if(!given)check(p==plan(c,fg))
      return Captured(owner,fg,DISPLAY,p.task,p.bounds?.let(::Rect)?:Rect(0,0,safe.width,safe.height),p.top?.packageName,safe)
    }catch(t:Throwable){safe.recycle();throw t}
  }
}
