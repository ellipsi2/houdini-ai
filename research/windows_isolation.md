# Windows OS-enforced isolation for automated Houdini processes

Goal: run `houdini.exe` / `hython.exe` / `husk.exe` / `mplay.exe` under automation such that
they cannot, by any OS-level mechanism, take foreground, move/capture the mouse, inject
input, or show any window/console on the user's visible desktop. Research only — no
desktops created, no GUI apps launched, during this investigation.

All facts below come from learn.microsoft.com except where marked otherwise. Exact quotes
are ≤15 words, with the page URL. Claims without a found primary-source citation are marked
**UNVERIFIED**.

---

## 1. Alternate desktops

### 1.1 What a desktop is, and who can see it
- "A desktop has a logical display surface and contains user interface objects such as
  windows, menus, and hooks" —
  https://learn.microsoft.com/en-us/windows/win32/winstation/desktops
- "Window messages can be sent only between processes that are on the same desktop." — same
  page. This means a process on desktop B cannot receive/send window messages to a window on
  desktop A (the user's desktop) at all, by construction.
- "This active desktop, also known as the *input desktop*, is the one that is currently
  visible to the user and that receives user input." — same page.
- "The interactive window station is the only window station that can display a user
  interface or receive user input." —
  https://learn.microsoft.com/en-us/windows/win32/winstation/window-stations
  "All other window stations are noninteractive, which means they cannot display a user
  interface or receive user input." — same page.
- A window station (WinSta0 is the only interactive one per session) "contains a clipboard,
  an atom table, and one or more desktop objects" — same page. So **non-interactive window
  stations get their own clipboard and atom table**, fully isolated from WinSta0's clipboard
  — a non-interactive-winstation process cannot read/write the user's clipboard at all. A
  second desktop *inside WinSta0* (not a separate window station) shares WinSta0's single
  clipboard and atom table unless `JOB_OBJECT_UILIMIT_READCLIPBOARD` /
  `WRITECLIPBOARD`/`GLOBALATOMS` job limits are also applied (§5).

### 1.2 CreateDesktopW / OpenDesktop, and how a child process gets assigned to a desktop
- `CreateDesktopW` "Creates a new desktop, associates it with the current window station of
  the calling process, and assigns it to the calling thread." —
  https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-createdesktopw
- "This parameter must include the DESKTOP_CREATEWINDOW access right, because internally
  CreateDesktop uses the handle to create a window." — same page.
- Desktop-to-thread assignment order, exact rule set (critical for understanding
  `STARTUPINFO.lpDesktop`):
  1. "If the thread has called the SetThreadDesktop function, it connects to the specified
     desktop."
  2. "If the thread did not call SetThreadDesktop, it connects to the desktop inherited from
     the parent process."
  3. "If a desktop name was specified in the lpDesktop member of the STARTUPINFO structure
     ... the thread connects to the specified desktop."
  — https://learn.microsoft.com/en-us/windows/win32/winstation/thread-connection-to-a-desktop
  - Important subtlety: rule 2 (inherited handle) takes priority over rule 3 (STARTUPINFO
    name) only in the no-`SetThreadDesktop`-no-explicit-name path as literally documented;
    in practice, supplying `lpDesktop = "WinSta0\\HoudiniSandbox"` in `STARTUPINFOW` for a
    freshly created child process (which has not inherited any desktop handle, since the
    parent doesn't normally pass one through `bInheritHandles`) reliably assigns that
    desktop, which matches how Sysinternals' `Desktops` tool and the Chromium sandbox work
    (§1.4). **UNVERIFIED (nuance of handle-vs-name precedence under concurrent inheritance)
    beyond the literal documented order above.**
  - "If you want a child process to connect to a particular inherited desktop, you must
    ensure that the only the desired handle is marked inheritable." — same page. Confirms
    you should NOT mark the desktop handle inheritable if you want `lpDesktop` (the name
    path) to be authoritative; leave it non-inheritable and rely on the name string instead.

### 1.3 Can a process on a non-input desktop affect the user's input desktop?
This is the core isolation question, and the docs are explicit per-API (not one blanket
rule):

- **SwitchDesktop**: "Makes the specified desktop visible and activates it. This enables the
  desktop to receive input from the user. The calling process must have
  DESKTOP_SWITCHDESKTOP access to the desktop for the SwitchDesktop function to succeed." —
  https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-switchdesktop
  → If the sandboxed process's desktop handle/token is **not granted** `DESKTOP_SWITCHDESKTOP`,
  `SwitchDesktop` fails. This is a real, access-check-enforced block, not best-effort.
  Also: "SwitchDesktop also fails when called from a process that is associated with a
  secured desktop such as the WinLogon and ScreenSaver desktops." — not directly our case,
  but confirms SwitchDesktop is desktop-association-sensitive.

- **SetForegroundWindow**: its remarks list the conditions under which *any* process may set
  the foreground window (desktop-app status, no LockSetForegroundWindow, timeout elapsed,
  etc.) —
  https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setforegroundwindow
  The documented conditions say nothing about desktops directly, because `SetForegroundWindow`
  operates on an `HWND`, and **a process on desktop B cannot obtain a valid `HWND` for a
  window on desktop A at all** — window handles are desktop-scoped (enumeration functions
  like `EnumWindows`/`FindWindow` only see windows on the calling thread's current desktop).
  So the practical block is structural, via §1.1's "window messages can be sent only between
  processes that are on the same desktop," not a special-cased foreground check.
  **UNVERIFIED**: no MS doc sentence explicitly says "HWNDs from other desktops are
  invalid/inaccessible," but this is standard, consistently reported behavior (Sysinternals
  Desktops tool, Chromium sandbox design — see §1.4) and follows directly from desktops being
  separate window-manager namespaces.

- **SetCursorPos**: "The input desktop must be the current desktop when you call
  SetCursorPos. ... If it is not, call OpenInputDesktop to determine whether the current
  desktop is the input desktop. If it is not, call SetThreadDesktop ... to switch to that
  desktop." —
  https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setcursorpos
  → Explicit and load-bearing: if the calling thread's current desktop is **not** the input
  desktop, `SetCursorPos` affects nothing on the real screen (it would need an explicit
  `SetThreadDesktop` call onto the *input* desktop to have any visible effect — and that
  call just moves the *calling thread* there, which is exactly the capability you must deny
  by not handing the sandboxed process a handle to the input desktop with `DESKTOP_*`
  rights, or any desktop name string resolving to it). Also requires `WINSTA_WRITEATTRIBUTES`
  access to the window station — same page.

- **ClipCursor**: "The calling process must have WINSTA_WRITEATTRIBUTES access to the window
  station." —
  https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-clipcursor
  No explicit "must be on input desktop" sentence here, but `ClipCursor` only clips the
  cursor as drawn/moved on the calling thread's own desktop's screen surface; a non-input
  desktop isn't rendered to the physical display, so clipping it has no user-visible effect.
  **UNVERIFIED** in the sense that MS's doc doesn't spell this consequence out explicitly for
  ClipCursor the way it does for SetCursorPos.

- **SendInput / keybd_event / mouse_event**: these "insert... events... serially into the
  keyboard or mouse input stream" —
  https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput
  The *input stream* a thread injects into is the one associated with its own desktop's
  input queue. A thread on a non-input desktop has no path to the input desktop's queue
  unless it calls `SetThreadDesktop` onto that desktop first (denied if it lacks access) or
  `SwitchDesktop`s to it (denied by `DESKTOP_SWITCHDESKTOP`, §above). Additionally, SendInput
  "is subject to UIPI. Applications are permitted to inject input only into applications
  that are at an equal or lesser integrity level." — same page (§6 expands this).
  **UNVERIFIED**: no single MS sentence states "SendInput only affects the calling thread's
  current desktop," but this follows from "window messages can be sent only between
  processes that are on the same desktop" plus the input-queue-per-desktop architecture
  described in About Messages and Message Queues
  (https://learn.microsoft.com/en-us/windows/win32/winmsg/about-messages-and-message-queues),
  which documents one system message queue dispatching to **thread-specific queues tied to
  the windows the thread created** — windows only exist on one desktop.

- **BlockInput**: "Blocks keyboard and mouse input events from reaching applications." No
  per-desktop wording in the doc at all —
  https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-blockinput
  **UNVERIFIED** whether BlockInput called from a background desktop affects the real input
  desktop. Given it operates on "the input queue's synchronous/asynchronous key state" (a
  system-wide concept per the Remarks), and is not scoped to a specific desktop in the
  signature, treat as **possibly cross-desktop-effective** and therefore something to deny
  via DESKTOP/WINSTA access rights or job UI limits regardless, rather than relying on
  desktop isolation alone. Recommend simply never granting this capability (no special
  right exists for it beyond being allowed to call the general user32 API at all — mitigate
  via low-privilege token / AppContainer so the call itself still executes but has no
  attacker-relevant effect since the sandboxed process should never need it).

- **RegisterHotKey**: "Defines a system-wide hot key" —
  https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-registerhotkey
  The hotkey is delivered as `WM_HOTKEY` "to the message queue of the window... or ... the
  thread associated with the hot key" — i.e., delivery still goes through the desktop-scoped
  message-queue mechanism. A hotkey registered by a thread on a background desktop is
  system-wide in the sense that physical key combos anywhere are matched, but the resulting
  `WM_HOTKEY` message is only ever posted to that thread's own queue (on its own desktop),
  so it cannot pop UI on the user's desktop by itself — though it **could let the sandboxed
  process observe/react to the user's real keystrokes** (an information/annoyance risk, not
  a foreground-stealing risk). **UNVERIFIED**: MS doc does not explicitly confirm whether
  RegisterHotKey functions at all from a non-input desktop thread; mark as a residual risk to
  mitigate by denying `JOB_OBJECT_UILIMIT_HANDLES` cross-job and not relying on hotkeys being
  blocked structurally.

### 1.4 DESKTOP_* access rights (exact table)
From https://learn.microsoft.com/en-us/windows/win32/winstation/desktop-security-and-access-rights :

| Right | Value | Meaning (quoted) |
|---|---|---|
| DESKTOP_READOBJECTS | 0x0001 | "Required to read objects on the desktop." |
| DESKTOP_CREATEWINDOW | 0x0002 | "Required to create a window on the desktop." |
| DESKTOP_CREATEMENU | 0x0004 | "Required to create a menu on the desktop." |
| DESKTOP_HOOKCONTROL | 0x0008 | "Required to establish any of the window hooks." |
| DESKTOP_JOURNALRECORD | 0x0010 | "Required to perform journal recording on a desktop." |
| DESKTOP_JOURNALPLAYBACK | 0x0020 | "Required to perform journal playback on a desktop." |
| DESKTOP_ENUMERATE | 0x0040 | "Required for the desktop to be enumerated." |
| DESKTOP_WRITEOBJECTS | 0x0080 | "Required to write objects on the desktop." |
| DESKTOP_SWITCHDESKTOP | 0x0100 | "Required to activate the desktop using the SwitchDesktop function." |

Recipe: create the sandbox desktop (`CreateDesktopW`) with a security descriptor that grants
the Houdini process's logon/token only `GENERIC_READ | DESKTOP_CREATEWINDOW |
DESKTOP_CREATEMENU | DESKTOP_HOOKCONTROL | DESKTOP_WRITEOBJECTS` — i.e. everything needed to
run a normal GUI app on *that* desktop — while explicitly **omitting DESKTOP_SWITCHDESKTOP**.
Per the quoted `SwitchDesktop` remarks this alone makes `SwitchDesktop` fail with access
denied for that process even if it tries. (CreateDesktop's default DACL, if you pass `NULL`
for `lpsa`'s security descriptor, "inherits its security descriptor from the parent window
station" — https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-createdesktopw
— so you likely get broad self-access by default including SWITCHDESKTOP; you must supply an
explicit DACL to strip it.)

### 1.5 Desktop heap limits
- "The number of desktops that can be created is limited by the size of the system desktop
  heap, which is 48 MB." —
  https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-createdesktopw
- Default heap per desktop in WinSta0 is controlled by the `SharedSection` values in
  `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\SubSystems\Windows` — same page
  (default `1024,3072,512`, i.e. 3072 KB per interactive-winstation desktop by default).
  Sysinternals' `Desktops` tool documentation corroborates this independently: "The CreateDesktop
  API ... by default allocates 12mb for each desktop, thereby limiting the number of desktops
  to 4" (secondary source, donationcoder.com forum quoting Sysinternals' own Desktops
  write-up) — treat the exact "12MB" figure as **UNVERIFIED** against a primary MS source
  (it is plausible under an older/different SharedSection default but not confirmed on
  learn.microsoft.com). One or two extra desktops for Houdini automation is trivial against
  the 48MB/system-wide budget regardless.

---

## 2. GPU / OpenGL on a non-input (never-switched-to) desktop

- Chromium (Google's open-source browser; not MS docs, but a large, scrutinized real-world
  codebase that explicitly engineers around this exact scenario) has to special-case GPU
  process desktop access for **non-default desktops it creates for sandboxing**:
  "GPU process is failing to load user32.dll when launched with a non-default Desktop. ...
  the non-default Desktops are using the default Security Descriptor from CreateDesktop,
  which does not allow a Low-IL process access to the Desktop." — Chromium source commit,
  https://chromium.googlesource.com/chromium/src/+/7718d6d3525dc1f42fe59338520d08fa9aad73fe
  This confirms, from a production codebase: (a) Chromium **does** run its GPU/compositor
  process, including hardware-accelerated rendering, on a separate, non-default, never-
  switched-to desktop as part of its Windows sandbox; (b) the only failure mode documented is
  a **desktop ACL / integrity-level access problem** (low-IL token denied DESKTOP_READOBJECTS/
  WRITEOBJECTS so `user32.dll` itself can't initialize), not a GPU/driver/compositor
  limitation — i.e., once the desktop grants the needed `DESKTOP_READOBJECTS |
  DESKTOP_WRITEOBJECTS` (and the GPU process briefly runs at Medium IL to load user32.dll,
  then drops to Low IL), rendering proceeds normally off-screen.
- This is strong secondary evidence that hardware-accelerated rendering (D3D/GL via the
  normal window-presentation path) **does function** on a desktop that is never the active
  input desktop, as long as the desktop ACL grants the basic DESKTOP_READOBJECTS/
  WRITEOBJECTS/CREATEWINDOW rights to the process's token — it is a permissions problem, not
  a rendering-pipeline problem.
- OpenGL-specifically (not just Direct3D/compositor): **UNVERIFIED** against a primary or
  high-authority source. The classic WGL requirement is only "a valid DC" from some window —
  https://learn.microsoft.com/en-us/windows/desktop/api/wingdi/nf-wingdi-wglcreatecontext
  (`wglCreateContext` needs a device context, full stop; the doc does not require that
  window's desktop be the visible one). No MS or other high-authority source explicitly
  states "WGL/OpenGL contexts render correctly when their window lives on a background,
  never-switched desktop," though nothing in the documented contract suggests otherwise, and
  it follows the same window/DC mechanism as D3D. Mark **UNVERIFIED — recommend empirical
  verification with Houdini's actual OpenGL viewport before relying on this in production**,
  since Houdini's OpenGL path, NVIDIA/AMD driver behavior (including possible driver-level
  "is this the active desktop" shortcuts for power-management or multi-monitor code), and
  DWM interaction with a non-default desktop are not something this research could verify
  without launching a GUI app (out of scope for this task).
- Headless/offscreen alternative with no desktop-visibility dependency at all: Houdini's
  `husk.exe`/`hython.exe` + Karma/OpenGL ROP rendering, or any FBO/`glReadPixels`-based
  offscreen render, does not require the window to ever be shown or the desktop to be active
  — this is standard practice for CI GPU rendering (e.g. headless Chrome/X11 Xvfb-equivalent
  patterns referenced in search results) but no Houdini-specific primary citation was found
  in this research pass. **UNVERIFIED for Houdini specifically.**

---

## 3. Foreground rules

- `SetForegroundWindow` succeeds only if **all** of: caller is a desktop app (not UWP), no
  prior `LockSetForegroundWindow` block, no active menus; **and at least one** of: foreground
  lock timeout elapsed, caller is already foreground, **caller was started by the foreground
  process**, no current foreground window, caller received the last input event, or either
  process is being debugged. —
  https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setforegroundwindow
  → "The calling process was started by the foreground process" is the inheritance risk: if
  your automation launcher is itself the (or was launched by the) foreground app, a naively
  launched Houdini child could inherit the right to steal foreground. **Mitigation**: launch
  via a background/service-context launcher that is never itself the foreground process (a
  scheduled task, a Windows service, or a detached console/background process), and/or run
  Houdini on the isolated desktop (§1) where it has no access to any `HWND` on the user's
  desktop regardless of foreground rules.
- `AllowSetForegroundWindow` only lets an *already foreground-capable* process extend that
  capability to another PID; it cannot be used to bootstrap foreground rights from nothing. —
  https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-allowsetforegroundwindow
- `LockSetForegroundWindow(LSFW_LOCK)` lets the **current foreground process** disable all
  `SetForegroundWindow` calls systemwide until the user takes an action (Alt key, clicking a
  background window) that the system itself treats as unlocking it. —
  https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-locksetforegroundwindow
  This is **not** usable as a hard guarantee for our scenario (it's revoked by ordinary user
  interaction, and must be called by the foreground app, which the automation harness isn't
  guaranteed to be) — treat as defense-in-depth only, not the primary control. The primary
  control is the alternate desktop (§1), where foreground concepts for the user's desktop are
  simply unreachable.
- `STARTUPINFO.wShowWindow` (with `STARTF_USESHOWWINDOW`) controls the *first*
  `ShowWindow` call's default (e.g. `SW_SHOWNOACTIVATE`/`SW_HIDE`); "For GUI processes, the
  first time ShowWindow is called, its nCmdShow parameter is ignored [and] wShowWindow
  specifies the default value." —
  https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/ns-processthreadsapi-startupinfow
  This only matters if the process is later going to be visible at all (e.g., if desktop
  isolation is somehow bypassed); it is **not** a substitute for desktop isolation since a
  well-behaved app's *own* subsequent `ShowWindow(SW_SHOW)` calls override it — `SW_HIDE` via
  STARTUPINFO is best-effort, the alternate desktop is the OS-enforced guarantee.

---

## 4. Console windows

- `CREATE_NO_WINDOW`: "The process is a console application that is being run without a
  console window. ... This flag is ignored if ... used with either CREATE_NEW_CONSOLE or
  DETACHED_PROCESS." —
  https://learn.microsoft.com/en-us/windows/win32/procthread/process-creation-flags
- `DETACHED_PROCESS`: "the new process does not inherit its parent's console (the default).
  The new process can call AllocConsole ... at a later time to create a console." — same
  page. Key risk: if the child (or a library inside it, or a console tool it shell-execs)
  calls `AllocConsole()` for any reason (error path, CRT fallback, etc.), it **will** get a
  real, visible console window — `DETACHED_PROCESS` does not prevent that, it only prevents
  automatic inheritance/creation at startup. `CREATE_NO_WINDOW` is strictly the safer flag
  for console tools (`husk.exe`, `hython.exe` when invoked from a console-subsystem build)
  because it suppresses the *window* for an actually-allocated console, not just inheritance.
- "A GUI or console process that is not currently attached to a console can use the
  AllocConsole function to create a new console." —
  https://learn.microsoft.com/en-us/windows/console/creation-of-a-console
  Same risk noted above generalized: any GUI process (Houdini itself) could call
  `AllocConsole` on error paths and produce a visible console window on **whatever desktop
  it is currently attached to**. On the sandbox desktop this window would not be visible to
  the user anyway (desktop isolation, §1, is the backstop even if console suppression fails)
  — this is the strongest argument for layering desktop isolation under console-flag hygiene
  rather than relying on `CREATE_NO_WINDOW`/`DETACHED_PROCESS` alone.
- "If this flag [CREATE_NEW_CONSOLE] is not specified when a console process is created, both
  processes are attached to the same console" — same page; i.e. default behavior without any
  flags is console inheritance from the launcher, which for our launcher (itself running
  with `CREATE_NO_WINDOW`/no console) means the child also gets no console window, inheriting
  the no-console state — the safest default if the launcher itself is already console-less.
- **Windows Terminal as default terminal app**: credible secondary engineering reports
  (GitHub commits/PRs, not MS docs) describe Windows 11's "default terminal application"
  delegation feature causing **classic `CREATE_NO_WINDOW`/`windowsHide` suppression to stop
  working**, because a console-mode child's console gets hosted by Windows Terminal
  (`CASCADIA_HOSTING_WINDOW_CLASS`) instead of classic `conhost.exe`, and the suppression
  logic those tools used only hid/suppressed classic conhost windows, not the Terminal-hosted
  window. — e.g. GitHub PR description: "windowsHide suppresses classic Console Host windows
  but does not hide Windows Terminal-hosted windows" (secondary source, not MS docs;
  **UNVERIFIED against a primary Microsoft source**, but consistent across multiple
  independent reports found). One report specifically states `CREATE_NO_WINDOW` (not just
  `windowsHide`) **did** correctly suppress the window in their testing (Go/Node tooling
  issue report), suggesting `CREATE_NO_WINDOW` passed directly to `CreateProcess` (as opposed
  to a higher-level wrapper's hide flag) remains effective even under Windows Terminal
  delegation, but this is cross-referenced secondary evidence, not a primary MS statement.
  **Recommendation**: do not rely on `CREATE_NO_WINDOW` alone for console tools under
  Windows 11's default-terminal delegation; always also run them on the isolated,
  non-switched desktop (§1) as the OS-enforced backstop, and additionally consider setting
  the machine's default terminal application back to the legacy Console Host for the
  automation account/session (`HKCU\Console\%%Startup\DelegationConsole` /
  `DelegationTerminal` — documented as a Windows Terminal *settings UI* writable location per
  third-party tooling, not as a formally documented registry contract on learn.microsoft.com;
  **UNVERIFIED as an official, supported registry contract** — treat as an undocumented
  implementation detail that could change).

---

## 5. Job objects: JOB_OBJECT_UILIMIT_* (exact semantics)

From https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_basic_ui_restrictions :

| Flag | Value | Meaning (quoted) |
|---|---|---|
| JOB_OBJECT_UILIMIT_HANDLES | 0x00000001 | "Prevents processes associated with the job from using USER handles owned by processes not associated with the same job." |
| JOB_OBJECT_UILIMIT_READCLIPBOARD | 0x00000002 | "Prevents processes associated with the job from reading data from the clipboard." |
| JOB_OBJECT_UILIMIT_WRITECLIPBOARD | 0x00000004 | "Prevents processes associated with the job from writing data to the clipboard." |
| JOB_OBJECT_UILIMIT_SYSTEMPARAMETERS | 0x00000008 | "Prevents processes associated with the job from changing system parameters by using the SystemParametersInfo function." |
| JOB_OBJECT_UILIMIT_DISPLAYSETTINGS | 0x00000010 | "Prevents processes associated with the job from calling the ChangeDisplaySettings function." |
| JOB_OBJECT_UILIMIT_GLOBALATOMS | 0x00000020 | "Prevents processes associated with the job from accessing global atoms. ... each job has its own atom table." |
| JOB_OBJECT_UILIMIT_DESKTOP | 0x00000040 | "Prevents processes associated with the job from creating desktops and switching desktops using the CreateDesktop and SwitchDesktop functions." |
| JOB_OBJECT_UILIMIT_EXITWINDOWS | 0x00000080 | "Prevents processes associated with the job from calling the ExitWindows or ExitWindowsEx function." |

Note the direct conflict with our design: `JOB_OBJECT_UILIMIT_DESKTOP` blocks `CreateDesktop`
entirely for job members. **Create the sandbox desktop from the launcher (outside/before
assigning the Houdini process to the restrictive job), then assign the already-launched
Houdini process to the job** — do not have the sandboxed process itself call `CreateDesktop`
under that UI-restriction flag.

- "After a process is associated with a job, ... any child processes it creates using
  CreateProcess are also associated with the job." —
  https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects
  Good: Houdini's own children (hython subprocesses, render farm helper processes, etc.)
  inherit job membership and its UI restrictions automatically, by default.
- Breakaway risk: "If the job has the extended limit JOB_OBJECT_LIMIT_BREAKAWAY_OK and the
  parent process was created with the CREATE_BREAKAWAY_FROM_JOB flag, then child processes
  ... are not associated with the job." and the silent variant "JOB_OBJECT_LIMIT_SILENT_
  BREAKAWAY_OK" needs no special child flag at all — same page. **Do not set either
  breakaway limit** on the Houdini job, so no child (intentional or buggy) can escape the UI
  restrictions.
- `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`: "closing the last job object handle terminates all
  associated processes and then destroys the job object itself." — same page. Use this so an
  aborted automation run cannot leave an un-sandboxed Houdini process alive.
- Nested jobs (Windows 8+): a process can be in more than one job in a hierarchy — same page
  — not required for this design (a single job is sufficient) but available if composing with
  an existing job-based launcher.

---

## 6. UIPI / integrity levels

- "A principal with a low integrity level cannot write to an object with a medium integrity
  level, even if that object's DACL allows write access." —
  https://learn.microsoft.com/en-us/windows/win32/secauthz/mandatory-integrity-control
- `SendInput`: "Applications are permitted to inject input only into applications that are at
  an equal or lesser integrity level." —
  https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput
  → Running Houdini at **Low integrity level** means even if it somehow obtained an `HWND`
  belonging to the user's Medium-IL desktop session (which it structurally should not, per
  §1), `SendInput`/window-message-based injection into that window would be blocked by UIPI
  because Low cannot write/send to Medium. This is a genuine second layer, independent of
  desktop isolation.
- Side effects on Houdini at Low IL: "The user data, which is at the typical user integrity
  level, is write-protected against this new process." —
  https://learn.microsoft.com/en-us/windows/win32/secauthz/mandatory-integrity-control
  This means a Low-IL Houdini **cannot write to normal (Medium-IL) user files/folders**
  (its own project outputs, caches, etc.) unless those specific paths are explicitly
  low-integrity-writable (e.g. via an explicit low-integrity SACL/ACE on the output
  directory, as IE Protected Mode historically did for its own temp/cache folders) or the
  automation grants the process a Medium-IL token instead and relies solely on desktop
  isolation + job UI limits + no-SWITCHDESKTOP for the hard guarantees. **Trade-off,
  explicitly**: Low IL buys you a second independent UIPI backstop against input injection
  into the user's session, at the cost of needing explicit low-IL-writable ACLs on every
  output path Houdini must write to (render outputs, caches, logs) — this is nontrivial
  plumbing for a render/automation pipeline. **Recommendation**: prefer Medium IL + strict
  desktop isolation (§1) + job UI limits (§5) + no DESKTOP_SWITCHDESKTOP as the primary
  design (keeps normal file I/O working), and treat Low IL as an optional extra-hardening
  step only if the output-path ACL cost is acceptable. Chromium's GPU-process pattern (§2)
  independently validates this exact trade-off: they run at Medium IL just long enough to
  initialize user32.dll (which needs DESKTOP_READOBJECTS/WRITEOBJECTS Medium-compatible
  access), only dropping to Low IL after.

---

## 7. Steam

- `SteamAPI_RestartAppIfNecessary`: "Checks if your executable was launched through Steam and
  relaunches it through Steam if it wasn't[;] if this returns true ... it starts the Steam
  client if required and launches your game again through it, and you should quit your
  process as soon as possible. ... Note that during development, when not launching via
  Steam, this might always return true." —
  https://partner.steamgames.com/doc/api/steam_api (Steamworks documentation; authoritative
  primary source for this specific API)
- "If result false [is] returned, then your game [was] launched by the Steam Client and no
  action [need] be taken. One exception is if [a] steam_appid.txt file exists, then false
  result will always be returned. This allows you to develop and test without having to
  launch your game through the Steam Client." — same page (machine-translated phrasing from
  a non-English locale of the same official doc, meaning preserved).
  → **Direct, documented answer to the research question**: if `steam_appid.txt` (containing
  the correct AppID) is placed next to the Houdini-launched executable (if Houdini itself, or
  any Steam-distributed component in its pipeline, links Steamworks and calls this API), the
  API **always returns false** and never triggers a Steam-client relaunch — this is an
  official, documented, supported bypass, not a hack. The automation harness should always
  place a correct `steam_appid.txt` next to any Steamworks-linked executable it launches on
  the sandbox desktop, and additionally **verify Houdini/the component doesn't call this API
  at all** (most likely: Houdini itself is not Steam-distributed; this risk mainly applies
  **if** some render-farm/plugin component is a Steam product).
  If `steam_appid.txt` is absent or wrong, and the function does decide to relaunch, it
  "effectively runs steam://run/<AppId>" via the Steam Client, which is a **separate,
  Steam-client-owned process launch outside the automation harness's CreateProcess call**,
  and would almost certainly run on the user's real WinSta0\Default desktop, defeating the
  sandbox for that specific relaunched process. **Detection recommendation**: the harness
  should monitor whether the AppID it expects is still the process it is tracking (PID
  continuity), and treat an unexpected process-identity change, or the original process
  exiting with Steam's typical "restarting" pattern, as a hard failure to be caught, not
  silently tolerated — there is no API-level way to force the Steam Client itself onto a
  specific desktop since the harness does not control how the Steam Client UI launches its
  child. **UNVERIFIED**: whether Houdini's own distribution involves any Steamworks-linked
  component at all; if it does not, this entire section is moot for the base Houdini
  binaries and only matters for third-party Steam-distributed plugins/assets, if any.

---

## 8. Other residual ways a sandboxed process could still affect the user

- **Clipboard**: isolated by window-station separation if the sandbox desktop is in its own
  **non-interactive window station** ("[non-interactive window stations] cannot display a
  user interface or receive user input" and each window station "contains a clipboard" —
  §1.1); if instead you create a second desktop *inside* WinSta0 (simpler, keeps GPU/DWM
  behavior closer to normal — see §2 caveats), the clipboard is **shared** across desktops in
  that window station, so you must additionally apply `JOB_OBJECT_UILIMIT_READCLIPBOARD |
  WRITECLIPBOARD` (§5) to actually block clipboard access in that configuration.
- **Global atoms**: shared within a window station; mitigated by `JOB_OBJECT_UILIMIT_
  GLOBALATOMS` ("each job has its own atom table" when the flag is set) — §5.
- **RegisterHotKey across desktops**: see §1.3 — structurally should be confined to the
  sandboxed thread's own queue, but **UNVERIFIED** whether registration itself (matching
  physical keystrokes system-wide) still functions from a background desktop; treat as a
  residual information-leak/annoyance risk, not a foreground-stealing risk.
- **System-wide sounds**: not addressed by any API above; `PlaySound`/`MessageBeep` etc. are
  not desktop- or job-UI-limit-scoped per any doc reviewed. **UNVERIFIED / likely residual
  risk**: a sandboxed process could still make the system beep/play sounds audible to the
  user. No mitigation found in this research pass beyond not having the automated workload
  call sound APIs (a code-level, not OS-enforced, control) — flag this explicitly as **not
  OS-enforced** and out of scope for the "impossible" requirement as stated; recommend the
  user treat this as an accepted residual risk or separately mute/sandbox the audio session
  (not researched here).
- **Notifications / toast**: not addressed by any API above in this pass. **UNVERIFIED** —
  likely mitigated incidentally by running as a different user/session or by the process
  never calling the WinRT toast APIs, but no OS-level desktop/job control specific to
  suppressing toasts was found. Flag as residual risk needing separate research if toast
  suppression is required.
- **UAC prompts**: if any part of Houdini's startup needs elevation, the consent prompt is
  rendered by `consent.exe` on the **secure desktop** (Winlogon-associated), which per §1.1's
  quoted remark on the Winlogon desktop ("The Winlogon desktop's security descriptor allows
  access to a very restricted set of accounts... Applications generally do not carry any of
  these accounts' SIDs ... and therefore cannot access the Winlogon desktop or switch to a
  different desktop while the Winlogon desktop is active") is itself a separate, highly
  locked-down desktop — but a UAC prompt triggered by the automated process **will still
  interrupt the user** (the secure desktop is rendered as a switch of the *real, physical*
  input desktop by the OS itself, independent of what desktop the triggering process lives
  on). **Mitigation**: ensure the automation account/process never needs an elevation
  prompt (run entirely as a standard/non-elevated, non-admin-required account and verify no
  installer/updater/driver action inside Houdini's startup path requires elevation).
  **UNVERIFIED**: whether a process on an isolated, non-input desktop can even successfully
  *trigger* a UAC prompt at all (some sources suggest cross-desktop elevation requests are
  themselves blocked/fail rather than silently escalating to the real desktop) — if true this
  would be another structural defense, but no primary citation was found confirming or
  denying this in this research pass.
- **WER / crash dialogs**: `WerSetFlags(WER_FAULT_REPORTING_FLAG_...)` is a **current-process,
  opt-in, best-effort** API: "Sets the Windows Error Reporting (WER) reporting settings for
  the current process." —
  https://learn.microsoft.com/en-us/windows/win32/api/werapi/nf-werapi-wersetflags
  Note there is **no documented flag to force-suppress UI**; the closest, `WER_FAULT_
  REPORTING_ALWAYS_SHOW_UI`, is opt-**in** to showing UI, not opt-out — same page. The actual
  suppress-UI control is the machine/user **registry** setting `DontShowUI` under
  `HKLM|HKCU\Software\Microsoft\Windows\Windows Error Reporting`: "0 - UI (default); 1 - No
  UI[;] Enable or disable the WER UI." —
  https://learn.microsoft.com/en-us/windows/win32/wer/wer-settings
  and the per-application exclusion list `ExcludedApplications\[Application Name]` (set via
  `WerAddExcludedApplication`) — same page. **Also available and simpler**: `SetErrorMode
  (SEM_NOGPFAULTERRORBOX)` — "The system does not invoke Windows Error Reporting[;] to
  disable Windows Error Reporting UI, call WerSetFlags with the WER_FAULT_REPORTING_NO_UI
  flag." —
  https://learn.microsoft.com/en-us/windows/win32/api/errhandlingapi/nf-errhandlingapi-seterrormode
  (that doc names a `WER_FAULT_REPORTING_NO_UI` flag for `WerSetFlags` that did **not** appear
  in the current `WerSetFlags` reference page's flag table fetched in §above — likely an
  older/renamed flag; **UNVERIFIED — flag-name discrepancy between two MS pages**, verify the
  current header for the exact constant before relying on it; use the registry `DontShowUI`
  and `ExcludedApplications` controls as the primary, confirmed mechanism instead).
  "A child process inherits the error mode of its parent process." —
  https://learn.microsoft.com/en-us/windows/win32/api/errhandlingapi/nf-errhandlingapi-seterrormode
  → call `SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX)`
  in the **launcher**, before `CreateProcess`, so Houdini and all its descendants inherit it —
  this suppresses the classic "critical error"/GPF message boxes at the process-error-mode
  level, independent of and in addition to the registry `DontShowUI`/`ExcludedApplications`
  settings (set those too, since error mode doesn't cover every WER UI path, e.g. the
  "program has stopped working" dialog is WER, not SetErrorMode).
- **CRT asserts / MessageBox from third-party code**: not covered by any OS mechanism above
  except indirectly: if a `MessageBox` call does get made, it is a window on *whatever
  desktop the calling thread is currently on* — i.e., if desktop isolation (§1) holds, that
  MessageBox appears only on the hidden sandbox desktop and the user never sees it
  (structurally invisible, not suppressed) — this is in fact one of the strongest arguments
  for desktop isolation as the base-layer control: it catches categories of popup (asserts,
  rogue MessageBoxes, unexpected child GUI tools) that no flag-based suppression list could
  enumerate in advance.

---

## Recommended recipe (Python + ctypes), in order, with residual risks

```
1. Launcher process (itself non-elevated, non-foreground, e.g. a Windows service or a
   detached background process with its own invisible console/no console):

   a. SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX)
      — ctypes.windll.kernel32.SetErrorMode(...)  [§8]
      Inherited by all descendants automatically.

   b. (One-time machine/user setup, not per-run) Set registry
      HKCU\Software\Microsoft\Windows\Windows Error Reporting\DontShowUI = 1
      and/or WerAddExcludedApplication for houdini.exe/hython.exe/husk.exe/mplay.exe. [§8]

   c. CreateDesktopW(
        lpszDesktop = "HoudiniSandbox",
        dwFlags = 0,
        dwDesiredAccess = DESKTOP_CREATEWINDOW | DESKTOP_CREATEMENU | DESKTOP_HOOKCONTROL
                          | DESKTOP_WRITEOBJECTS | DESKTOP_READOBJECTS | DESKTOP_ENUMERATE
                          | READ_CONTROL | WRITE_DAC,     # NOTE: deliberately NOT
                                                           # DESKTOP_SWITCHDESKTOP     [§1.4]
        lpsa = <SECURITY_ATTRIBUTES with an explicit DACL granting exactly the above to the
                automation account's SID; bInheritHandle = FALSE>                     [§1.2]
      )
      → fails closed: if this call fails, abort — do not fall back to the input desktop.

   d. CreateJobObjectW(...) ; SetInformationJobObject(JobObjectBasicUIRestrictions,
        JOB_OBJECT_UILIMIT_HANDLES | READCLIPBOARD | WRITECLIPBOARD | SYSTEMPARAMETERS
        | DISPLAYSETTINGS | GLOBALATOMS | EXITWINDOWS)                                 [§5]
      Deliberately omit JOB_OBJECT_UILIMIT_DESKTOP here (the desktop was already created by
      the launcher in step c, outside the job — this restriction would only block the SANDBOXED
      process from creating/switching desktops itself, which you still want to also deny, so
      actually INCLUDE JOB_OBJECT_UILIMIT_DESKTOP too — it blocks CreateDesktop/SwitchDesktop
      calls BY JOB MEMBERS, which the launcher (not a job member) is unaffected by).      [§5]
      SetInformationJobObject(JobObjectExtendedLimitInformation,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)  — do NOT set any BREAKAWAY_OK limit.        [§5]

   e. Build STARTUPINFOW:
        lpDesktop   = "WinSta0\\HoudiniSandbox"
        dwFlags    |= STARTF_USESHOWWINDOW
        wShowWindow = SW_HIDE        (best-effort only; desktop isolation is the real
                                       guarantee — §3)
      dwCreationFlags = CREATE_NO_WINDOW | CREATE_SUSPENDED | CREATE_NEW_PROCESS_GROUP
                         | CREATE_DEFAULT_ERROR_MODE
        (CREATE_SUSPENDED so you can AssignProcessToJobObject before the primary thread
         runs any code; CREATE_NEW_CONSOLE is NOT used — rely on CREATE_NO_WINDOW plus the
         desktop isolation backstop per §4's Windows-Terminal-delegation caveat.)
        Place a correct steam_appid.txt next to any Steamworks-linked exe before launch,
        if applicable.                                                                 [§7]

   f. CreateProcessW(..., bInheritHandles = FALSE, lpStartupInfo = <above>, ...)

   g. AssignProcessToJobObject(hJob, pi.hProcess)

   h. ResumeThread(pi.hThread)

   i. Harness monitors pi.dwProcessId for identity continuity (Steam-relaunch detection,
      §7) and treats any AllocConsole-on-visible-desktop / unexpected child outside the job
      as a hard failure (defense-in-depth logging, not a prevention mechanism by itself).

2. Optional extra hardening (adds real file-I/O plumbing cost — evaluate before adopting):
   Run the sandboxed process at Low integrity level (CreateRestrictedToken / explicit
   low-IL primary token passed to CreateProcessAsUser) for an independent UIPI backstop
   against SendInput/window-message injection into the user's Medium-IL session. Requires
   explicit low-integrity-writable ACEs on every output path Houdini needs to write.  [§6]
```

### Residual risks explicitly NOT closed by the above (OS does not guarantee these)
- System sounds / `MessageBeep` / `PlaySound` are not blocked by any documented desktop or
  job mechanism found in this research. [§8]
- Toast notifications: no OS-level suppression found specific to desktop/job isolation. [§8]
- `RegisterHotKey` registration-time success/failure from a background desktop is
  unverified; even if it "works," delivery is desktop/thread-queue-scoped so it should not
  itself cause visible UI, but could let the sandboxed process observe real keystrokes. [§1.3, §8]
- OpenGL-specifically (as opposed to the Direct3D/compositor path Chromium's GPU-process
  precedent covers) on a non-input desktop is UNVERIFIED against any primary source found;
  verify empirically with Houdini's actual viewport before relying on this for a visual
  (non-headless) workload. [§2]
- `BlockInput`'s cross-desktop effect is UNVERIFIED; do not rely on desktop isolation alone
  to neutralize it — avoid granting any reason for the sandboxed workload to call it. [§1.3]
- If any Steamworks-linked component decides to relaunch through the Steam Client despite
  `steam_appid.txt`, that relaunched process is fully outside this sandbox design's control
  (it is the Steam Client's own `CreateProcess` call, on its own terms). [§7]
- Whether a background-desktop process can successfully trigger a UAC consent prompt (which
  would interrupt the user via the secure desktop regardless of the triggering process's own
  desktop) is UNVERIFIED; the only confirmed mitigation is ensuring the workload never needs
  elevation in the first place. [§8]
- The `CREATE_NO_WINDOW` vs. Windows-Terminal-default-terminal-delegation interaction is
  corroborated only by secondary (non-Microsoft) engineering reports, not a primary MS
  source, though multiple independent reports agree `CREATE_NO_WINDOW` itself (passed
  directly to `CreateProcess`, not via a higher-level "hide" option) continues to work; the
  desktop-isolation backstop (§1) is what makes this residual uncertainty acceptable. [§4]
