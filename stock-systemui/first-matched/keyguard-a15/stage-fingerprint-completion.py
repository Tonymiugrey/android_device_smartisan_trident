"""Wire verified Android 15 results into the original R1 completion paths."""

import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from port_r2_gallery import canonical_smali_digest
from port_shortcuts_location import disassemble, edit, prepare, replace_once


source, session_jar = (Path(item) for item in sys.argv[1:3])
with_listening = sys.argv[3:] == ["--listening"]
assert not sys.argv[3:] or with_listening
base = "3c47451d5608d940232434fd2c1f2e929bd34b95c211311eed038d0089ad304f"
package = "com/smartisanos/keyguard"
manager = f"L{package}/KeyguardFingerprintManager;"
monitor = f"L{package}/KeyguardUpdateMonitor;"
session = f"L{package}/R1FingerprintSession;"
get_session = f"getR1FingerprintSession(){session}"
manager_path = f"{package}/KeyguardFingerprintManager.smali"
monitor_path = f"{package}/KeyguardUpdateMonitor.smali"
original_listener = f"{package}/KeyguardUpdateMonitor$2.smali"
original_callback = f"{package}/KeyguardFingerprintManager$3.smali"
listener_path = f"{package}/KeyguardFingerprintManager$StateListener.smali"
helpers = {f"{package}/R1Fingerprint{class_name}.smali" for class_name in (
    "Policy", "Session", "Session$Request", "Session$AcceptedResult",
)}
changed = {manager_path, monitor_path, original_listener, original_callback}
if with_listening:
    helpers.update(f"{package}/R1FingerprintRuntime{suffix}.smali"
                   for suffix in ("", "$1", "$2", "$2$1"))
    changed.add(listener_path)


def wire(tree):
    disassemble(session_jar, tree)
    path = tree / manager_path
    code = replace_once(path.read_text(), ".field private mHandler:Landroid/os/Handler;",
                        f".field private mR1FingerprintSession:{session}\n\n"
                        ".field private mHandler:Landroid/os/Handler;")
    code += f"""
.method {get_session}
    .registers 2

    iget-object v0, p0, {manager}->mR1FingerprintSession:{session}
    return-object v0
.end method
"""
    path.write_text(code)

    path = tree / monitor_path
    path.write_text(path.read_text() + f"""
.method {get_session}
    .registers 2

    iget-object v0, p0, {monitor}->mFpm:{manager}
    if-eqz v0, :no_session
    invoke-virtual {{v0}}, {manager}->{get_session}
    move-result-object v0
    return-object v0

    :no_session
    const/4 v0, 0x0
    return-object v0
.end method
""")
    edit(path, "cancelWaitingFingerprint()V", lambda method: replace_once(
        method, "    return-void", f"""    invoke-virtual {{p0}}, {monitor}->{get_session}
    move-result-object v0
    if-eqz v0, :r1_completion_cleared
    invoke-virtual {{v0}}, {session}->cancelDeferredCompletion()V
    :r1_completion_cleared
    return-void"""))

    original_user = (f"    invoke-static {{}}, {monitor}->getCurrentUser()I\n\n"
                     "    move-result v2")
    finish = f"""    invoke-virtual {{p0}}, {monitor}->{get_session}
    move-result-object v0
    if-eqz v0, :r1_rejected_completion
    invoke-virtual {{v0}}, {session}->consumeDeferredUser()I
    move-result v2
    if-ltz v2, :r1_rejected_completion
    invoke-virtual {{p0}}, {monitor}->forceRemoveFingerprint()V"""
    old_force_remove = f"    invoke-virtual {{p0}}, {monitor}->forceRemoveFingerprint()V\n\n"

    def bind_user(method):
        method = replace_once(method, old_force_remove, "")
        method = replace_once(method, original_user, finish)
        return replace_once(method, "    return-void",
                            "    :r1_rejected_completion\n    return-void")

    edit(path, "handleFingerprintAuthenticated()V", bind_user)
    switch = f"    iput-boolean v3, p0, {monitor}->mSwitchingUser:Z"
    edit(path, "handleUserSwitched(ILandroid/os/IRemoteCallback;)V", lambda method: replace_once(
        method, switch, switch + f"\n\n    invoke-direct {{p0}}, {monitor}->cancelWaitingFingerprint()V"))

    def guard_listener(method):
        owner = f"L{package}/KeyguardUpdateMonitor$2;"
        start = re.compile(
            r"(?m)^    invoke-static \{\}, Lcom/smartisanos/utils/R1UserReadiness;"
            r"->hasVerifiedLegacyBiometricTransport\(\)Z\s+move-result v3\s+"
            r"if-nez v3, (:\w+)\s+return-void")
        match, = start.finditer(method)
        gate = f"""    iget-object v3, p0, {owner}->this$0:{monitor}
    invoke-virtual {{v3}}, {monitor}->{get_session}
    move-result-object v3
    if-eqz v3, :r1_unverified_result
    invoke-virtual {{v3}}, {session}->isDeliveringVerifiedResult()Z
    move-result v3
    if-nez v3, {match[1]}
    :r1_unverified_result
    return-void"""
        method = method[:match.start()] + gate + method[match.end():]
        cancel_waiting = f"    invoke-static {{v3}}, {monitor}->-wrap6({monitor})V"
        return replace_once(method, cancel_waiting, cancel_waiting + f"""
    invoke-virtual {{v3}}, {monitor}->{get_session}
    move-result-object v3
    if-eqz v3, :r1_unverified_result
    invoke-virtual {{v3}}, {session}->deferCompletion()Z
    move-result v3
    if-eqz v3, :r1_unverified_result
""")

    edit(tree / original_listener, "onAuthenticationSucceeded()V", guard_listener)
    edit(tree / original_callback,
         "onAuthenticationSucceeded(Landroid/hardware/fingerprint/FingerprintManager$AuthenticationResult;)V",
         lambda method: replace_once(method, "Fingerprint;->getFingerId()I",
                                     "Fingerprint;->getBiometricId()I"))
    if with_listening:
        wire_listening(tree)


def wire_listening(tree):
    runtime = f"L{package}/R1FingerprintRuntime;"
    listener = f"L{package}/KeyguardFingerprintManager$StateListener;"
    callback = "Landroid/hardware/fingerprint/FingerprintManager$AuthenticationCallback;"
    field = f"mR1AuthenticationCallback:{callback}"
    session_field = f"mR1FingerprintSession:{session}"
    m = tree / manager_path
    m.write_text(replace_once(m.read_text(), f".field private {session_field}",
                              f".field private {field}\n\n.field private {session_field}"))
    store_fpm = f"    iput-object v0, p0, {manager}->mFpm:Landroid/hardware/fingerprint/FingerprintManager;"
    edit(m, f"<init>(Landroid/content/Context;Landroid/os/Handler;{listener})V",
         lambda method: replace_once(method, store_fpm, store_fpm + f"""
    invoke-static {{p1, v0, p2, p3}}, {runtime}->create(Landroid/content/Context;Landroid/hardware/fingerprint/FingerprintManager;Landroid/os/Handler;{listener}){session}
    move-result-object v0
    iput-object v0, p0, {manager}->{session_field}

    new-instance v0, L{package}/KeyguardFingerprintManager$3;
    invoke-direct {{v0, p0}}, L{package}/KeyguardFingerprintManager$3;-><init>({manager})V
    iput-object v0, p0, {manager}->{field}
"""))
    edit(m, "isUnlockWithFingerprintPossible(I)Z", lambda method: replace_once(
        method,
        "invoke-virtual {v0}, Landroid/hardware/fingerprint/FingerprintManager;->hasEnrolledFingerprints()Z",
        "invoke-virtual {v0, p1}, Landroid/hardware/fingerprint/FingerprintManager;->hasEnrolledFingerprints(I)Z"))
    edit(m, "startListeningForFingerprint()V", lambda method: f""".method private startListeningForFingerprint()V
    .registers 4

    iget-object v0, p0, {manager}->{session_field}
    if-eqz v0, :done
    invoke-virtual {{v0}}, {session}->hasPendingCompletion()Z
    move-result v1
    if-nez v1, :done
    invoke-static {{}}, Landroid/app/ActivityManager;->getCurrentUser()I
    move-result v1
    invoke-direct {{p0, v1}}, {manager}->isUnlockWithFingerprintPossible(I)Z
    move-result v2
    if-eqz v2, :done
    iget-object v2, p0, {manager}->{field}
    invoke-virtual {{v0, v1, v2}}, {session}->start(I{callback})Z
    move-result v0
    if-eqz v0, :done
    const/4 v0, 0x1
    invoke-direct {{p0, v0}}, {manager}->setFingerprintRunningState(I)V
    iget-object v0, p0, {manager}->mStateListener:{listener}
    invoke-interface {{v0}}, {listener}->onAuthenticationInit()V
    :done
    return-void
.end method""")
    edit(m, "stopListeningForFingerprint()V", lambda method: f""".method private stopListeningForFingerprint()V
    .registers 2

    iget-object v0, p0, {manager}->{session_field}
    if-eqz v0, :clear_state
    invoke-virtual {{v0}}, {session}->cancel()V
    :clear_state
    const/4 v0, 0x0
    invoke-direct {{p0, v0}}, {manager}->setFingerprintRunningState(I)V
    return-void
.end method""")
    event = f"    iget v0, p0, {manager}->mFingerprintRunningState:I"
    edit(m, "updateFingerprintListeningState(Z)V", lambda method: method.replace(
        event, f"""    if-eqz p1, :r1_decided
    iget-object v0, p0, {manager}->{session_field}
    if-eqz v0, :r1_no_listening
    invoke-static {{}}, Landroid/app/ActivityManager;->getCurrentUser()I
    move-result v1
    invoke-virtual {{v0, v1}}, {session}->canListen(I)Z
    move-result v1
    if-nez v1, :r1_decided
    :r1_no_listening
    const/4 p1, 0x0
    :r1_decided
{event}""", 1))

    listener_file = tree / listener_path
    listener_file.write_text(listener_file.read_text()
                             + "\n.method public abstract onFingerprintPolicyChanged()V\n.end method\n")
    implementation = tree / original_listener
    implementation.write_text(implementation.read_text() + f"""
.method public onFingerprintPolicyChanged()V
    .registers 2

    iget-object v0, p0, L{package}/KeyguardUpdateMonitor$2;->this$0:{monitor}
    invoke-static {{v0}}, {monitor}->-wrap23({monitor})V
    return-void
.end method
""")

    callbacks = tree / original_callback
    owner = f"L{package}/KeyguardFingerprintManager$3;"
    get_owner = f"    iget-object v0, p0, {owner}->this$0:{manager}"
    error = "onAuthenticationError(ILjava/lang/CharSequence;)V"
    success = ("onAuthenticationSucceeded("
               "Landroid/hardware/fingerprint/FingerprintManager$AuthenticationResult;)V")
    for method in (error, success):
        edit(callbacks, method, lambda code: code.replace(
            get_owner, get_owner + f"""
    const/4 v1, 0x0
    invoke-static {{v0, v1}}, {manager}->-set1({manager}I)I
""", 1))
    edit(callbacks, error, lambda method: replace_once(method, ".registers 4", ".registers 5"))


prepare(source, base, wire, changed,
        Path(os.environ["R1_BUILD_ARTIFACTS"]), Path(os.environ["R1_BUILD_OUTPUT"]),
        added=helpers, smali_digest=canonical_smali_digest)
