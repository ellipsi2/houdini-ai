# Houdini 22.0.466 Indie (Steam, Windows 11): official control mechanisms and focus/UI-blocking behaviour

Install root `HFS` = `G:\SteamLibrary\steamapps\common\Houdini Indie`.
Evidence notation:
- `zip:<archive>!<entry>` = offline help in `HFS\houdini\help\<archive>.zip` (22.0 authoritative). Online equivalent: `https://www.sidefx.com/docs/houdini/<entry without .txt>.html`.
- `file:<path>:<line>` = a local file in the install.
- `web:<url>` = fetched online. SideFX forum staff/FAQ pages are marked as such. Third-party pages are marked (3P).
- UNVERIFIED = not confirmed from a source or by a safe local read. Nothing here was run: Houdini, hython and hbatch were not launched.

---------------------------------------------------------------------------
## 0. What is physically in the install (file:)

- `bin\hindie.steam.exe` (the Steam launcher binary), `bin\hython.exe`, `bin\hython3.13.exe`, `bin\hbatch.exe`, `bin\hscript.exe`, `bin\hcmd.exe`, `bin\hcommand.exe`, `bin\HARS.exe`, `bin\hkey.exe`, `bin\hserver.exe`, `bin\mplay.exe`, `bin\husk.exe`, `bin\karma.exe`, `bin\mantra.exe`, `bin\steam_api64.dll`, `bin\steam_appid.txt`. No `houdini.exe`/`houdinifx.exe`/`hindie.exe` is present in `bin`.
- `steam_appid.txt` (root and `bin`) contains `502570`. `HIndie_Win_InstallScript.vdf` registers `HKLM\SOFTWARE\Side Effects Software\Houdini 22.0.466` and `ActiveVersion=22.0.466`.
- `houdini\python3.13libs\` has `hou.py`, `_hou.pyd`, `hrpyc.py`, `hwebserver.py`, `_hwebserver.pyd`, `hdefereval.py`, `hapi.pyd`, `houdiniengineutils.py`. `houdini\python3.11libs\` is also present but contains only pure-Python packages. No `hapi.pyd` or `hou.py` was seen there (UNVERIFIED where the 3.11 binaries live; there is also `HFS\python311`).
- `python313\lib\site-packages\rpyc` is version 4.1.0 (`rpyc.egg-info\PKG-INFO:3`); `plumbum` is bundled.
- `bin\Qt_plugins\platforms\` has `qwindows.dll`, `qoffscreen.dll`, `qminimal.dll`.
- `bin\mcp.exe` is the movie converter (zip:ref!utils/mcp.txt:2-15), not Model Context Protocol.
- `HFS\Readme.txt` mentions only `houdini`/`houdinicore`/`hkey`; it is generic and not Steam-specific.

---------------------------------------------------------------------------
## 1. hython / hbatch (headless)

### 1.1 Capabilities
- hython is a Python shell that adds `$HHP` to `sys.path` and imports `hou`. It accepts `.hip` files on the command line. `-b` makes it handle openport commands while waiting for console input. By default it does NOT listen on openport sockets. (zip:hom!commandline.txt:140-157)
- In a plain Python interpreter, `import hou` also initialises a Houdini session and runs `123.cmd/123.py` and `456.cmd/456.py`. It checks out a license, by default a Batch/Engine one. (zip:hom!commandline.txt; section "Licensing")
- `hou.releaseLicense()` releases the license while the interpreter keeps running. (zip:hom!commandline.txt "Licensing"; zip:hom!hou/releaseLicense.txt)
- `hou.isUIAvailable()` returns False in the command-line interpreter and in MPlay, because `hou.ui` is not available there. (zip:hom!hou/isUIAvailable.txt)
- `hou.hipFile` in hython (zip:hom!hou/hipFile.txt):
  - `load(file_name, suppress_save_prompt=False, ignore_load_warnings=False)` always acts as if `suppress_save_prompt` is on.
  - `save(file_name=None, save_to_recent_files=True)` always acts as if `save_to_recent_files` is off.
  - `clear(suppress_save_prompt=False)` always acts as if `suppress_save_prompt` is on.
  - `hasUnsavedChanges()` always returns True.
  - `load`/`merge` raise `hou.LoadWarning` unless `ignore_load_warnings=True`.
  - `load`/`merge` raise `hou.OperationFailed` while cooking, shutting down or saving.
- `hou.exit(exit_code=0, suppress_save_prompt=False)`: when called from outside the GUI (non-graphical shell), the save dialog is not shown and `suppress_save_prompt=True` is implied. It raises `SystemExit`. (zip:hom!hou/exit.txt)
- Rendering from hython/hbatch:
  - Mantra, Karma/husk and 3rd-party ROPs work.
  - The Flipbook ROP (`out/flipbook`, since 20.5) "can be used in non-graphical applications, such as hbatch or hython". It needs a Vulkan-compatible graphics device. (zip:nodes!out/flipbook.txt)
  - The OpenGL ROP is deprecated in 22.0 and uses Vulkan. (zip:nodes!out/opengl.txt)
- `hrender` is a small script that starts hbatch and issues render commands: `hrender [-w -h -b -t -o -v -I] -c <cop>|-d <rop> file.hip [imagefile]`, with `-F`, `-f s e`, `-i` for frames. (zip:ref!utils/hrender.txt)
- `hscript` (the standalone hscript interpreter, `hscript [-h] [-q] [-u] [-v] [file.hip ...]`) is the non-graphical HScript shell. (zip:ref!utils/hscript.txt)
- `hou.hscript(command) -> (stdout, stderr)`; multiple commands can be joined with `;` or newline. (zip:hom!hou/hscript.txt)

### 1.2 Unavailable in hython
- `hou.ui` and everything under it, and `hdefereval`. `hdefereval` raises `ImportError` at import when `hou.isUIAvailable()` is False. (file:`houdini\python3.13libs\hdefereval.py:240`)
- Viewers (SceneViewer, GeometryViewport, flipbook from a pane, Python panels, `PySide` UI): these need the GUI. (Inference from `isUIAvailable`; UNVERIFIED as an exhaustive list.)
- `hou.ui.*` scripted-UI calls (displayMessage, etc.) are part of the unavailable module. What they return or do if called from hython is UNVERIFIED (not documented).

### 1.3 Startup scripts (zip:hom!locations.txt:58-95)
Searched along the Houdini path ($HOUDINI_PATH):
- `pythonX.Ylibs/pythonrc.py`: very early, before the UI and before assets load.
- `pythonX.Ylibs/ready.py`: after non-graphical components and HDAs have loaded.
- `pythonX.Ylibs/uiready.py`: after the UI is ready. It runs ONLY in interactive sessions.
- `scripts/123.py`: when started without a hip file. Only the first one found in the path runs. The doc says "Only Houdini FX runs 123.py" (Core runs `houdinicore.py`). Whether Indie runs it is UNVERIFIED; Indie uses FX features, but the doc does not say.
- `scripts/456.py`: whenever a scene is loaded, including a new scene.
- `scripts/beforescenesave.py` and `afterscenesave.py` run around saves. (zip:hom!locations.txt)
- The docs say hython/`import hou` run 123/456 (zip:hom!commandline.txt). They do not explicitly say hython runs `pythonrc.py`/`ready.py` (UNVERIFIED but likely).
- `HOUDINI_SCRIPT_PATH`: "path of directories where Houdini searches for scripts" (`.cmd` for hscript, `.tcl/.tk`, ...). It is not the python startup path. (zip:ref!env.txt:1850)
- `hou` also appends `<each $HOUDINI_PATH dir>/scripts/python` to `sys.path`. (zip:hom!commandline.txt "Licensing")
- Command-line files on the `houdini` command: "`.hip`, `.cmd` or `.py` scripts, `.hda` libraries". A literal `waitforui` token among the files delays the following files until the GUI is available. (zip:ref!commandline.txt)

### 1.4 Command-line flags
Documented flags are for the GUI `houdini` command (zip:ref!commandline.txt), see section 4. For hython/hbatch no flag list is in the local help (UNVERIFIED beyond `-b` for hython and `-R` mentioned in the licensing guide).
- Env var `HOUDINI_HYTHON_LIC_OPT` sets license options for all hython/hbatch. (zip:ref!env.txt:3379)
- `HOUDINI_SCRIPT_LICENSE` is deprecated in favour of `--skip-licenses`/`--check-licenses` since H19. (web:https://www.sidefx.com/docs/houdini/licensing/system.html)
- hython license order (web:https://www.sidefx.com/docs/houdini/licensing/system.html): `[[Engine, Core, FX], [Engine EDU, EDU], [Engine Indie, Indie], [Apprentice]]`.

---------------------------------------------------------------------------
## 2. Remote control of a RUNNING Houdini (GUI or hython)

### 2.1 hrpyc (rpyc 4.1.0)
- Docs: zip:hom!rpc.txt. Online: `https://www.sidefx.com/docs/houdini/hom/rpc.html`.
- Local source: file:`houdini\python3.13libs\hrpyc.py`.
  - `start_server(port=18811, use_thread=True, quiet=True)` (hrpyc.py:36). With `use_thread=True` it returns the `threading.Thread` it created (a non-daemon thread). `use_thread=False` runs the server in the calling thread (the main thread if called there).
  - There is no host parameter. The internal default is `--host 0.0.0.0` (hrpyc.py:57-59), so it binds ALL interfaces. rpyc `SlaveService` is the "classic" service, giving full remote arbitrary code execution, and there is no authentication (`options.authenticator = None`). zip:hom!rpc.txt says "does not do any authentication".
  - `import_remote_module(server="127.0.0.1", port=18811, name="hou")` returns `(connection, hou_proxy)` (hrpyc.py:157). It sets `sync_request_timeout=None`. It wraps `hou` so the helper thread's global time is synced to and from the main thread (hrpyc.py `_RemoteHouAttrWrapper`).
- Docs caveat: proxies do not support `==` etc.; compare `.path()` strings. (zip:hom!rpc.txt "Notes")
- Threading in a GUI session: the rpyc `ThreadedServer` handles each connection in its own thread, so `hou` calls run OFF the main thread. The docs describe this as "separate thread". Whether this is safe for scene mutation is UNVERIFIED in official text. The only official-staff text found is a forum post (see 2.6).
- Binding to 0.0.0.0 may trigger a Windows Defender Firewall prompt on first listen. This is general Windows behaviour, UNVERIFIED for Houdini specifically.

### 2.2 hwebserver (`hou.webServer` is the older alias; `hwebserver` is the module)
- Local help: zip:hom!hou/webServer/run.txt, `.../apiFunction.txt`, `.../index.txt`. Online: `https://www.sidefx.com/docs/houdini/hwebserver/index.html`.
- Local source: file:`houdini\python3.13libs\hwebserver.py:42` (module `run(*args, **kwargs)`, delegates to the per-thread `Server`).
- Documented signature (hwebserver.py:49-51 and zip): `run(port=8008, debug=False, max_num_threads=4, in_background=None, reload_source_changes=None, max_in_memory_file_upload_size=None, max_request_size=None, settings=None, ports=[])`.
- The 22.0 docstring (hwebserver.py:98-140) also lists these parameters: `verbosity`, `port_callback`, `up_to_port`, `use_free_port_on_failure`. They are not in the USAGE line or in the zip doc, so the exact signature of those is UNVERIFIED. They appear only in the parameter text.
- `in_background=None` resolves to True in a graphical session and False otherwise. With False it never returns until Ctrl+C / Ctrl+Break or `requestShutdown()`. (zip:hom!hou/webServer/run.txt)
- Threading, from the docs: "Any calls in the `hou` package acquire a global lock, and Python handler functions must acquire the GIL, so handlers cannot usually run concurrently." And for `apiFunction`: "There is no guarantee which thread the server will call the API function from, so you cannot rely on thread-specific results such as `hou.frame`." (zip:hom!hou/webServer/run.txt, `apiFunction.txt`)
- Bind address: default is "any address (0.0.0.0)". It can be changed through `setSettingsForPort(settings, port_name)` keys `PORT`, `MAX_PORT`, `ALLOW_SYSTEM_PORT`, `ADDRESS`, `IPV6`, `ALLOWED_HOSTS`, `USE_X_FORWARDED_HOST`. (hwebserver.py:162-230, 1393-1424) Whether `ADDRESS` can be set to `127.0.0.1` through `run(settings=...)` for the main port is UNVERIFIED. The doc describes `settings` as only "the CORS whitelist". The per-port setter is the documented route.
- `apiFunction(namespace=None, return_binary=False, arg_types=None, ports=[])`: POST to `/api` with form `cmd_function=...&args` or `json=["ns.func",[args],{kwargs}]`. Returns JSON or binary. (zip:hom!hou/webServer/apiFunction.txt)
- `urlHandler(path, is_prefix=False, ports=[])`, plus WebSocket support (`webSocket` decorator/class, "Python3 only") and WSGI/ASGI mounting. (hwebserver.py:296-370, 1317-1366)
- The 3P fxhoudinimcp (healkeiser) is described as "189 MCP tools over Houdini's official hwebserver". (3P: PyPI houdini-agent-panel 0.8.46 page, via search result)

### 2.3 openport / hcommand / hcmd / hou.hscript
- `openport [-e] [-q] [-s] [-w] [-i ipmask] [-r unix_command] <port>`, also `openport -a [-p]`, `openport` (list). It lets the `hcommand` program send textport commands from another process. (zip:commands!openport.txt)
  - `-s` allows only "safe" commands.
  - `-i` is the IP mask. The default is `+.+.+.+`, meaning only the local machine.
  - `-a` picks a free port.
  - `-c` is "Windows-only; with -r pops up a window showing command output. Without -c, no window pops up."
- `hcommand.exe`, `hcmd.exe`: they exist in `bin`. The local help contains no usage page for `hcommand`. The `hcmd` tool was described by SideFX staff on the Steam forum as the runner for HDK standalone programs (see section 5). `hcommand` options and wire protocol are UNVERIFIED (not run, no doc).
- `hou.hscript(command)`: see 1.1. In a GUI, the hscript `message` command (zip:commands!message.txt) can display message boxes; avoid it.
- `closeport <port>` is the counterpart (referenced from openport).

### 2.4 hdefereval (file:`houdini\python3.13libs\hdefereval.py`)
- GUI-only (raises ImportError in hython, line 240).
- `executeDeferred(code, *args, **kwargs)` (line 21): run in the main thread when the event loop is idle; non-blocking. `code` is a string expression (eval'd in `__main__`), a callable, or a code object. Args are only valid with a callable. Aliases: `execute_deferred`.
- `executeDeferredAfterWaiting(code, num_waits, *args, **kwargs)` (line 32): waits N event-loop callbacks first.
- `executeInMainThreadWithResult(code, *args, **kwargs)` (line 43): blocks the calling thread until done and returns the result. It re-raises the exception (traceback discarded). Per the source, never call it from the main thread (it would wait forever on a condition variable).
- Implementation: it registers a `hou.ui.addEventLoopCallback` (the callback is removed when the queue empties). So the hook only runs when the UI event loop is spinning (see 2.5 and section 6 for modal dialogs).
- Helpers: `in_separate_thread` decorator, `do_work_in_background_thread` generator pattern.
- Docs mention it only in config_menus.txt:781-800 (run code after a dialog fully closes) and the PDG events page (zip:tops!events.txt:82-102: "it isn't safe to start another cook, change parameters or open UI dialogs from" event-handler threads, use `hdefereval`). SideFX staff on the forum also said "There isn't any documentation" for it (web:https://www.sidefx.com/forum/topic/67118/#post-285971).

### 2.5 hou.ui event-loop APIs (zip:hom!hou/ui.txt)
- `hou.ui.addEventLoopCallback(callback)` (line 1738): called "whenever Houdini's event loop is idle... approximately every 50ms, unless Houdini is busy processing events". `removeEventLoopCallback(callback)` raises `hou.OperationFailed` if not registered. `eventLoopCallbacks()` lists them.
- `hou.ui.postEventCallback(callback)`: called once, next in the loop. `removePostedEventCallback`.
- `hou.ui.waitUntil(condition_callback)`: keeps calling the callback until it returns True, while Houdini stays responsive. This blocks the calling script (a shelf script / main-thread script) but not the UI.
- `hou.ui.processPendingEvents()` is marked `#status: ni` (not implemented).
- `hou.ui.isUserInteracting()` / `setUserInteracting()`: flag for viewport/scrub interaction.
- `hou.ui.triggerUpdate()`, `hou.ui.updateMode()` / `setUpdateMode()` (Auto vs manual update).
- `hou.setUpdateMode(hou.updateMode.Manual)` and the `-n` option (manual cook mode, section 4) stop automatic recooking. See zip:hom!hou/updateMode.txt (UNVERIFIED, not read).

### 2.6 Thread-safety rules for `hou` in a GUI session
Official text found:
1. PySide6 code must run on Houdini's main thread, i.e. from a shell tool or the scene file's Houdini module. "Do not run the example code below in a Python shell. It will not work and may even crash Houdini." (zip:hom!cb/qt.txt:13)
2. hwebserver: "Any calls in the `hou` package acquire a global lock" (see 2.2).
3. `acquire_hom_lock` in `hou.inlineCpp`: "to ensure threadsafe access to the C++ object when the Python code is being run in a separate thread." (zip:hom!extendingwithcpp.txt:122)
4. PDG event handlers run on cook threads, and "isn't safe to ... open UI dialogs from" them. (zip:tops!events.txt:82)
5. Some functions have explicit main-thread checks. `hou.setMaxThreads` "may only be called from the main thread" (zip:hom!hou/setMaxThreads.txt:16). `TopNode` functions raise "This function can only be called from the main thread" (forum, web:https://www.sidefx.com/forum/topic/74242/).
6. SideFX staff forum post: off-main-thread PDG Python work "will cause mayhem and probably crash if the functions they use are not thread safe". They suggest `hdefereval.executeInMainThreadWithResult`. (web:https://www.sidefx.com/forum/topic/67118/#post-285971)
UNVERIFIED: there is no official statement that hrpyc/hwebserver worker-thread `hou` calls are fully safe for scene edits in a GUI. The conservative pattern, which the 3P MCP projects also use, is: network thread -> `hdefereval.executeInMainThreadWithResult(fn)` or `executeDeferred`.
Staff/forum notes (not official docs): a thread that calls `hou` and then `join()`s can hang because of HOM_AutoLock (3P forum: `https://forums.odforce.net/topic/43461-...`).

---------------------------------------------------------------------------
## 3. Houdini Engine

### 3.1 HARS and HAPI session types
- `hapi` package: "Python wrapper of HAPI". "A session is an instance of the HARS executable, which is a complete headless Houdini." (zip:hapi!index.txt)
- `hapi.pyd` ships in `houdini\python3.13libs` (file:). The package is documented in zip:hapi (e.g. `hapi/index`). HAPI headers are in `toolkit\include\HAPI\`, libs in `bin\libHAPI.dll`, `libHAPIL.dll`.
- Session creators (zip:hapi!*.txt):
  - `createThriftSocketSession(host_name: str, port: int, session_info: SessionInfo) -> Session` (TCP).
  - `createThriftNamedPipeSession(pipe_name: str, session_info) -> Session` ("Windows named pipe or a Unix domain socket").
  - `createThriftSharedMemorySession(shared_mem_name: str, session_info) -> Session`.
  - `createInProcessSession(session_info) -> Session`: "one such session per host process".
  - `createCustomSession(session_type, session_info)`. `sessionType` enum is `Inprocess, Thrift, Custom1..3, Max`.
- Server starters, each returns a PID `int`: `startThriftSocketServer(options: ThriftServerOptions, port: int, log_file: str)`, `startThriftNamedPipeServer(options, pipe_name, log_file)`, `startThriftSharedMemoryServer(options, shared_mem_name, log_file)`. `ThriftServerOptions` has `autoClose`, `timeoutMs`, `verbosity`, `sharedMemoryBufferType`, `sharedMemoryBufferSize`.
- `hapi.initialize(session, cook_options, use_cooking_thread, cooking_thread_stack_size, houdini_environment_files, otl_search_path, dso_search_path, image_dso_search_path, audio_dso_search_path)`. "No license check is done during this step. Only when you try to load an asset library (OTL) do we actually check for licenses." (zip:hapi!initialize.txt)
- `hapi.pythonThreadInterpreterLock(session, locked)` is needed when HAPI is called from Python in threaded mode. (zip:hapi!pythonThreadInterpreterLock.txt)
- `hapi.license` enum includes `HoudiniEngineIndie`, `HoudiniIndie`. (zip:hapi!license.txt)
- Useful calls for control: `loadHIPFile`, `saveHIPFile`, `createNode`, `cookNode`, `getParm*`/`setParm*`, `renderCOPToImage`, `renderTextureToImage`, `extractImageToFile`, `saveGeoToFile`. All exist as entries in zip:hapi.
- HARS CLI example (3P Qiita 2020, `https://qiita.com/sho7noka/items/f1c3045fcc6b6f8d306c`): `HARS -a -s 9090` before `createThriftSocketSession('localhost', 9090)`; one client at a time. This is for 18.5 and is UNVERIFIED for 22.0. `HARS.exe` was not run, so its current options are UNVERIFIED.
- SessionSync: runs a Houdini Engine server INSIDE a GUI Houdini so an Engine client can connect. Start with `houdini -hess=pipe:<name>` | `-hess=port:<1024-65535>` | `-hess=shared:<ring|fixed>:<MB>:<name>` (zip:ref!commandline.txt) or via the SessionSync pane. It synchronises HDA, curve and input data types only. (zip:ref!henginesessionsync.txt) It is a way to drive a live GUI session through HAPI; scope limited to the synchronised data types.
- `hou.startHoudiniEngineDebugger` exists (zip:hom!hou/startHoudiniEngineDebugger.txt); the SessionSync doc says SessionSync "replaces the Houdini Engine Debugger".
- The 22.0 news for Engine: SOP camera support in HAPI, COP HDAs, int16/int32 image extraction (zip:news!22/engine.txt).

### 3.2 Houdini Engine Indie licensing
- SideFX FAQ #459, "Houdini Engine Indie" (web, Japanese page: `https://www.sidefx.com/ja/faq/question/houdini-engine-indie/`): it is a Houdini with no GUI. It cannot open the Houdini Indie UI. It can run command-line renders and simulations on a farm. It can load HDAs into Maya/3ds Max/Unreal/Unity via plugins. It can be installed on a computer that has no Houdini Indie license. Up to 3 per account. The license consists of two keystrings: Houdini Engine Indie (plug-in and batch) and Renderer (Indie/Apprentice) for Mantra.
- Product page: Indie commercial entities may buy up to 3 Houdini Indie and 3 Houdini Engine licenses (web:https://www.sidefx.com/products/houdini-indie/). "GET HOUDINI ENGINE INDIE FOR FREE" appears on that page.
- hython license order for Indie mode is `[Engine Indie, Indie]` (web:https://www.sidefx.com/docs/houdini/licensing/system.html), so with only the Steam Indie license, hython uses `Indie` (a full Indie license).
- Staff forum statement: hython works with Indie plus Engine Indie licenses installed (web:https://www.sidefx.com/ja/forum/topic/61948/, 2019, build ~17.5).
- "Houdini Engine Indie" works only with Indie files and assets (3P summary, iRender, 2026).

---------------------------------------------------------------------------
## 4. Hiding / backgrounding the GUI; focus, mouse and blocking behaviours

### 4.1 Documented GUI command-line options (zip:ref!commandline.txt)
`houdini [options] [files]`:
- `-foreground` / `-background`: macOS/Linux terminal behaviour only (backgrounding the process). No Windows effect is documented.
- `-geometry=<W>x<H>+<X>+<Y>` (can be negative; no spaces), `-span`, `-screen <N>`: window placement. A negative or off-screen X/Y could place the window off-screen, but this is UNVERIFIED.
- `-s <name>` / `-desktop <name>`: pane layout to start in.
- `-j<N>`: max threads. `-n`: start in "manual" cook mode.
- `-r` / `-R <render_delegate>`: LOP Scene Viewer delegate. `-apprentice`, `-core`, `-indie`: license mode.
- `--activity-timeout=<h:m|min>`: autosave, release the license and quit when idle, then "puts up a message ... closes once that message is dismissed". This is a dialog that blocks the exit until dismissed, so avoid it.
- `waitforui`, `-openrecenthip[N]`, `-hess=...`, `-profile-startup[=file]`.
- There is NO documented "start minimized", "start hidden", "no window" or "headless GUI" flag. Exit codes: 0 ok, 1 generic, 2 misuse, 3 license failure, 4 socket communication failure, 5 UI-definition parse error.
- The local help documents these for `houdini`; whether `hindie.steam.exe` accepts them is UNVERIFIED. It is the same GUI app launched through Steam.

### 4.2 Environment variables relevant to popups/splash (zip:ref!env.txt)
- `HOUDINI_NO_SPLASH`: disables the splash screen (line 2366).
- `HOUDINI_NO_START_PAGE_SPLASH=1`: no "Start Here" page and no anonymous-usage-statistics permission page (line 128).
- `HOUDINI_DISABLE_FILE_LOAD_WARNINGS`: "suppresses the dialog that displays warnings encountered while loading a file" (line 36).
- `HOUDINI_PROMPT_ON_CRASHES=0`: the Send Crash popup would never prompt (line 109).
- `HOUDINI_DISABLE_VIEWER_MESSAGES=1`: no viewport messages (line 785).
- `HOUDINI_MESSAGE_COMMAND`, `HOUDINI_CONFIRM_COMMAND`: external programs used to display messages and confirmations (lines 1440-1443). Their exact scope is UNVERIFIED.
- `HOUDINI_DISABLE_BACKGROUND_HELP_INDEXING` (line 1780), `HOUDINI_UI_QUEUE_SIZE` (line 1133).
- Debug image dumps: `HOUDINI_OGL_VIEWPORT_PATH`, `_BEAUTY_PATH`, `_SNAPBUFFER_PATH`, `_PICKBUFFER_PATH` + `HOUDINI_OGL_FILECOUNT` (lines 1584-1625) write viewport buffers as image files for debugging. They are debug paths, not a supported capture API. UNVERIFIED for the Vulkan viewport in 22.0 (the env var `HOUDINI_VULKAN_VIEWER` is "obsolete as the OpenGL renderer is no longer available", line 3606).
- No env var documented to start minimized or hidden. UNVERIFIED that none exists.
- `QT_QPA_PLATFORM`: the install ships `qoffscreen.dll` and `qminimal.dll` (file:`bin\Qt_plugins\platforms`). Official docs say nothing about running the GUI offscreen. SideFX forum users set `QT_QPA_PLATFORM=xcb` on Linux/Wayland in `houdini.env` (web:https://www.sidefx.com/forum/topic/104219/). Whether `QT_QPA_PLATFORM=offscreen` gives a working Houdini 22 GUI (Vulkan viewport, flipbook) on Windows is UNVERIFIED and untested.

### 4.3 hou.ui functions that open windows or block (zip:hom!hou/ui.txt)
Modal dialogs (block the calling script until closed, UI stays responsive; the dialog appears and may take focus):
- `displayMessage(text, buttons=('OK',), severity=hou.severityType.Message, default_choice=0, close_choice=-1, help=None, title=None, details=None, details_label=None, details_expanded=False, suppress=hou.confirmType.NoConfirmType) -> int`. `severityType.Fatal` "will exit Houdini after the user closes the dialog".
- `displayConfirmation(text, severity=..., help=None, title=None, details=None, details_label=None, suppress=hou.confirmType.OverwriteFile) -> bool` (has a "don't show again" checkbox).
- `displayCustomConfirmation(...)`, `readInput(message, buttons=('OK',), ... initial_contents=None) -> (int, str)`, `readMultiInput(...)`.
- `selectFile(start_directory=None, title=None, collapse_sequences=False, file_type=hou.fileType.Any, file_types=(), pattern=None, default_value=None, multiple_select=False, image_chooser=False, chooser_mode=...)`, `selectFromList`, `selectFromTree`, `selectNode`, `selectMultipleNodes`, `selectAttrib`, `selectNodeData`, `selectParm`, `selectParmTuple`, `selectParmTag`, `selectColor`, `selectRawColor`.
Non-modal windows: `openRenderDialog(rop_node)`, `openRenameSelectedDialog`, `showFloatingParameterEditor`, `showFloatingDetailsViewWindow`, `openParameterExpressionEditor`, `openPreferences`, `displayNodeHelp`, `openFileEditor`, `openColorEditor`, `openValueLadder`, `showInFileBrowser(file_path)` (opens Explorer), `createDialog(ui_file)`, `hou.ui.setFullscreen/toggleFullscreen`.
Status-bar only (no window): `setStatusMessage(message, severity)`, `statusMessage()`.
- Dialogs raised by built-in actions are not documented one by one. Known ones: save-changes prompt on `hipFile.load/clear` (suppress with `suppress_save_prompt=True`), `hou.exit` save prompt (`suppress_save_prompt=True`), the file-load warnings dialog (env var above or `ignore_load_warnings=True`), the overwrite confirmation (`suppress=hou.confirmType.OverwriteFile`).
- Whether a modal dialog stops `addEventLoopCallback` callbacks (and so `hdefereval` and hrpyc-via-hdefereval): UNVERIFIED. The `hdefereval` docs/mentions say it is used "to defer work until after a dialog is dismissed" (staff forum, web:https://www.sidefx.com/forum/topic/67118/#post-285971) which suggests the queue does not run while a modal is open. Test to confirm.
- Focus: no official doc describes focus-stealing. UNVERIFIED for every item in this section. Anything that creates a new top-level window (the dialogs above, MPlay, Render View, floating panels) is a candidate for foreground activation by Windows.

### 4.4 Capturing viewport images without UI popups
- Flipbook API (zip:hom!hou/FlipbookSettings.txt, `SceneViewer.txt`):
  - `viewer = hou.ui.paneTabOfType(hou.paneTabType.SceneViewer)`; `s = viewer.flipbookSettings().stash()` (copy, so the dialog's settings are unchanged); `s.frameRange((f, f))`; `s.output("C:/x/flip$F4.png")`; `s.outputToMPlay(False)`; `viewer.flipbook(viewer.curViewport(), s)`.
  - `SceneViewer.flipbook(viewport=None, settings=None, open_dialog=False)`: "If `open_dialog` is True, the flipbook dialog is presented to the user, otherwise a flipbook is launched immediately."
  - `outputToMPlay(True)` sends images to an interactive MPlay session. `output(filename)` writes a file sequence directly, and may run "simultaneously" with MPlay if both are set. The doc example uses `outputToMPlay(True) # or: flipbook_options.output(filename)`. Whether `outputToMPlay(False)` + `output(path)` guarantees no MPlay window is UNVERIFIED (implied, not stated).
  - Other settings: `useResolution(bool)`, `resolution((w,h))`, `outputZoom(100|75|50|25)`, `beautyPassOnly(bool)` (clean 16-bit linear image, no handles/guides/decorations), `renderAllViewports`, `visibleObjects`, `visibleTypes`, `antialias(...)`, `useMotionBlur`, `sessionLabel`, `appendFramesToCurrent`, `leaveFrameAtEnd`, `backgroundImage`, `gamma`, `LUT`, `initializeSimulations`.
  - Progress UI shown during a flipbook: UNVERIFIED.
- HScript equivalent `viewwrite [options] <viewername> [<output_files>]` with `-f s e`, `-i`, `-r resx resy`, `-R current|beauty|all`, `-M` (also to MPlay), `-S session_label`, `-q aa`, `-v pattern`, `-t visible|geo|not_geo|all`, `-E`, `-c`. (zip:commands!viewwrite.txt) `viewsnapshot` only stores snapshots in viewer memory (`-t/-d/-h/-c`), not files. (zip:commands!viewsnapshot.txt)
- `SceneViewer.qtWindow()` returns a new Qt window parented to the main window. The doc does not cover grabbing images from it. `QWidget.grab()` on the viewport is UNVERIFIED (the viewport is a Vulkan surface).
- Non-GUI route: the Flipbook ROP in `/out` (since 20.5), params Render/Render Control/Valid Frame Range/Start/End/Inc, "can be used in non-graphical applications, such as hbatch or hython", needs a Vulkan device. (zip:nodes!out/flipbook.txt; the OpenGL ROP is deprecated at 22.0.) Output-file parameter names are UNVERIFIED (the doc here lists only the render and frame-range parameters plus the standard scripts tab).
- `hou.GeometryViewport` has no image-saving method in the local docs (`saveViewToCamera(camera_node)` saves the view to a camera only). `GeometryViewportSettings` and `hou.ui.paneTabs()` are not covered further here.
- `hou.ui.flashMessage`-like viewport overlay: `SceneViewer.flashMessage(imagefile, msg, duration=1.0, viewport=None)` shows an on-viewport message (zip:hom!hou/SceneViewer.txt:615).

### 4.5 Scene load/save without prompts (GUI)
- `hou.hipFile.load(file_name, suppress_save_prompt=True, ignore_load_warnings=True)`, `hou.hipFile.clear(suppress_save_prompt=True)`, `hou.hipFile.save(file_name=None, save_to_recent_files=False)`. Also `saveAndBackup()`, `saveAsBackup()`, `saveAndIncrementFileName()`, `merge(...)`, `isLoadingHipFile()`, `isShuttingDown()`, `setName`. Source: zip:hom!hou/hipFile.txt. `hou.exit(exit_code, suppress_save_prompt=True)` to quit cleanly. (zip:hom!hou/exit.txt)
- Raises `hou.OperationFailed` if called while the scene is cooking, saving, or shutting down.
- Saving a hip file with Indie writes `.hiplc` (see section 5).

---------------------------------------------------------------------------
## 5. Indie limitations and Steam specifics

### 5.1 Indie limits (official)
- Render resolution: SideFX FAQ #542 "What are the restrictions to rendering with Houdini Indie?": "There are no resolution restrictions for generating images with Houdini Indie and any third party renderers supported by Indie. There used to be a render restriction for image sequences but that was removed in Houdini 18.0.416 and higher." (web:https://www.sidefx.com/faq/question/rendering-with-indie/). Older pages (still mirrored: the Steam store text and `products/houdini-indie_old`) say 4096x4096 for animations; that is superseded by the FAQ above.
- Commercial terms (web:https://www.sidefx.com/products/houdini-indie/, extracted by a summariser, so treat wording as approximate): annual gross revenue of commercial and contracting entities does not exceed $100K USD; funding in the last 24 months below $1,000,000; up to three Houdini Indie and three Houdini Engine Indie licenses; one supplementary license for a second machine, single artist, one machine at a time; "Houdini Indie cannot be used in the same pipeline as commercial versions of Houdini"; "Houdini Indie uses its own file format for saving scenes and assets"; third-party renderers RenderMan, Arnold, Redshift, V-Ray, 3Delight, OctaneRender; built-in Karma XPU. The EULA has the full terms. Python/HDK are not mentioned on the product page. Price on the page: $299/1yr, $449/2yr.
- File formats: Indie saves `.hiplc`, `.hdalc`, `.otllc`, `.piclc`, etc. (the "lc" = limited commercial). Source: Born Digital (3P, Japanese reseller) product-comparison table `https://support.borndigital.co.jp/hc/ja/articles/360009050533-...` and Unity/Unreal plugin docs listing `.otllc/.hdalc` (zip:unity!about.txt:78; zip:unreal!assets.txt:5). An `.hiplc` file cannot be freely loaded in commercial Houdini; `.hipnc` files from Apprentice load into Indie in "non-commercial mode" (forum, 3P user reports). SideFX offers conversion when upgrading to FX (forum, user claim, UNVERIFIED).
- `hou.licenseCategory()` returns `hou.licenseCategoryType.Indie` for Indie (enum values: Commercial, Indie, Education, ApprenticeHD, Apprentice; zip:hom!hou/licenseCategory.txt, `licenseCategoryType.txt`).
- hython/hbatch with Indie: allowed. SideFX license docs list hython's Indie-mode license list as `[Engine Indie, Indie]` (web:https://www.sidefx.com/docs/houdini/licensing/system.html). A SideFX staff forum reply says hython works with Indie plus Engine Indie. A 3P forum reply says "hbatch or hython ... will consume an Engine license which are free with Indie" (odforce).
- Karma, husk, mantra, PDG/TOPs, HQueue: 22.0 docs say DOP-level features (MPM, COP Pyro, Ripple) are available in "Houdini FX, Houdini Apprentice, Houdini Indie, and Houdini Education" (zip:news!21/mpm.txt:122, 22/copernicus.txt:232). The FAQ #459 says the Engine Indie license includes a Renderer (Indie/Apprentice) keystring for Mantra. For Karma, PDG and HQueue limits on Indie, no explicit official statement was found (UNVERIFIED). The product page lists Karma XPU.
- The Steam store text confirms the Indie license terms (web search result for `store.steampowered.com/app/502570`, older text).

### 5.2 Steam-edition specifics
- Steam uses the Steam DRM as the license manager. Forum staff: "the only available license on Steam for purchase is Indie, and Steam will be the place to run it (and update it)" (web:https://www.sidefx.com/forum/topic/92891/). A Steam user reply says it uses Steam DRM and cannot run daily builds (3P user, 2020).
- Launching: Steam staff (DamienSideFX, Steam Community thread, `https://steamcommunity.com/app/502570/discussions/0/1640919103679487723/`): "hindie.steam.exe is the executable used when launching houdini via steam." "when manually launching a steam executable, steam will detect it's not been launched via steam, and will exit it and launch the executable itself. (that is why hindie returns immediately when run in cmd)". He says `houdini.env` is the way to set env vars. This is the Steam-standard relaunch check (it is the staff statement for an older version; behaviour in 22.0.466 is UNVERIFIED).
- Contradicting user report (Steam Community, `.../3409804429010117024/`): launching `Steam/steamapps/common/Houdini Indie/bin/hindie.steam.exe` directly works without opening Steam first, "the licensing system will work". UNVERIFIED for 22.0.466. So the question "can the app be started with env vars from an external program without the Steam client" has contradictory evidence: needs a test.
- Second instances: the Steam FAQ (referenced in the thread) allows a second instance; disable Steam cloud saves if it hangs. UNVERIFIED details.
- Steam licensing for command-line tools (DamienSideFX, `.../1640919103671076878/`, HDK program `hcmd`): non-Steam-launched executables that need a Houdini license "is not telling steam what its appid is... When launched from the bin folder, your application actually uses the steam_appid.txt in that folder". Copying `steam_appid.txt` next to the executable fixes "No licenses could be found". This is the same mechanism hython needs when launched from a different cwd (relevant if a controller starts `hython.exe` with another working directory; UNVERIFIED for hython).
- Steam installs have no license server (`sesinetd`) and no `hkey` license management (`hkey.exe` is present). For a render node on a Steam install, a user got hython working by pointing `hkey.exe` at the SideFX server and activating free Engine Indie licenses, then running `bin\hython.exe` (3P forum, `https://www.sidefx.com/ja/forum/topic/77414/`).
- Any Indie license is per-user and can be launched with `hindie --skip-license-modes=commercial,education,apprentice` (SideFX FAQ, web:https://www.sidefx.com/faq/question/how-can-i-use-both-indie-and-education-licenses-on-my-computer/). Not directly applicable to the Steam binary.
- Windows registry for the Steam build is set by `HIndie_Win_InstallScript.vdf` (file:`HFS\HIndie_Win_InstallScript.vdf`), as in section 0.

---------------------------------------------------------------------------
## 6. What is new in Houdini 21 / 22 for AI, MCP, remote control, automation

Offline help (`news.zip`, entries `20/*`, `20_5/*`, `21/*`, `22/*`):
- Full-text search of all help zips (excluding images) for `MCP`, `Model Context Protocol`, `LLM`, `large language`, `copilot`, `Claude`, `ChatGPT`, `OpenAI`, `AI assistant` found NO Houdini AI-assistant or MCP feature. The only "MCP" hit is the `mcp.exe` movie converter. The "AI" hits are machine-learning features (Denoise AI COP in 21; ML Deformer, Neural Cellular Automata COPs, ML Train GSplats in 22; zip:news!21/copernicus.txt:239, 22/ml.txt, 22/crowds.txt).
- 22.0 platform: Python 3.13.10, Python 3.11 as separate build, PySide6 6.8.3, Linux Arm preview, new math library. (zip:news!22/platforms.txt:41-42, 92) 21: main builds on Qt 6.5.3, Python 3.10 dropped (zip:news!21/platforms.txt:14-18).
- 22.0 licensing: "Improved experience for apprentice users", better login licensing, applications start hserver on all platforms. Requires sesinetd 21.0.679+ to serve H22 licenses. (zip:news!22/licensing.txt)
- 22.0 PDG: Python Script TOP has Load Scene File and Apply Wedges for out-of-process hython cooks (zip:news!22/pdg.txt:21).
- 22.0 Engine/HAPI: SOP camera, COP HDAs (zip:news!22/engine.txt).
- 20.0 viewport news: `-profile-startup` for all Houdini apps including hython/hbatch (zip:news!20/viewport.txt:7).
- Nothing in the offline 22.0 news about new remote-control APIs beyond the above.

Online / press (web, not in the local help):
- Houdini 22 keynote (London, June 22, 2026): AI is one of two headline technologies with 3D Gaussian splatting. SideFX showed an "Apex Script Comfort Package": a VS Code extension, a Python panel inside Houdini, and an Apex Script MCP server (curated syntax/functions/examples plus a validator of generated code), for generating APEX rigging code. It was a "sneak peek", described as heading to SideFX Labs, "early preview", "not in the core product yet". (Jon Peddie Research, 2026-07-29, `https://www.jonpeddie.com/news/sidefx-and-nvidia-bring-mcp-powered-ai-agents-to-houdini-22s-rigging-workflow-at-siggraph-2026/`; GraphicSpeak 2026-07-30, `https://gfxspeak.com/featured/the-buzz-on-mcp-inside-the-sidefx-houdini-hive/`.) These are third-party press reports, not a SideFX document.
- SideFX forum thread "APEX MCP integration" (topic 104597, Sept 2026): a user asks where to get it; no SideFX staff answer on the page. As of that thread the MCP server was not publicly available from SideFX (UNVERIFIED beyond the thread contents).
- The official "What's New in H22" page (`https://www.sidefx.com/products/whats-new-in-h22/`) mentions no AI-assistant or MCP feature in the text retrieved.
- No official SideFX general-purpose Houdini MCP server was found. Third-party servers exist and all use the official mechanisms above: NodeArchitect (SideFX forum topic 103890; built-in MCP server; mentions "cook-deadlock prevention for agent-triggered scene evaluation", smoke-tested on 22.0.368), fxhoudinimcp (over hwebserver), houdini-agent-panel (PyPI, Python panel inside Houdini, Python 3.13 + Qt6 on H22), houdini-bridge-mcp (GitHub). These are 3P and unreviewed here.

---------------------------------------------------------------------------
## 7. Key gaps (all UNVERIFIED, would need a safe live test)
1. Whether `hindie.steam.exe` launched directly (not through Steam) from an external controller with custom env vars works in 22.0.466 and whether it needs the Steam client running.
2. Whether any combination of flags/env (`-geometry` off-screen, `QT_QPA_PLATFORM=offscreen`, window-hiding by Win32 calls) yields a fully working GUI Houdini with no visible window and no focus theft. No official support is documented.
3. Whether `flipbook()` with `outputToMPlay(False)` + `output(path)` never spawns MPlay or a progress window, and whether it works when the main window is occluded or minimised (Vulkan swapchain).
4. Whether Qt modal dialogs pause `hou.ui.addEventLoopCallback` (and hence `hdefereval`).
5. Exact `hcommand.exe`/`hcmd.exe`/`HARS.exe` options in 22.0 (not run; only the openport side is documented).
6. Whether hrpyc/hwebserver worker-thread `hou` calls are safe for scene edits in the GUI without `hdefereval` (only indirect official statements).
7. Karma/PDG/HQueue availability on Indie: no explicit official statement found.
8. Whether hython under the Steam install needs the Steam client running (the Steam-appid mechanism is documented only for HDK programs).
