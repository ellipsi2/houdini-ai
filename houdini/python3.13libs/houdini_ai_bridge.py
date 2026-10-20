"""Houdini AI bridge: lets the houdini-ai MCP server run Python inside this GUI session.

Listens on 127.0.0.1 (random port, random token). Each request runs on Houdini's main
thread through hdefereval, i.e. inside Houdini's own event loop. Nothing here touches
the mouse, the keyboard or window focus. While a request runs, a guard keeps it from
opening modal dialogs or activating windows in the user's session.
"""

import ast
import atexit
import contextlib
import hmac
import io
import json
import os
import secrets
import socket
import threading
import traceback

import hdefereval
import hou
from PySide6 import QtCore, QtWidgets

SESSION_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "HoudiniAI", "sessions")
MAX_OUTPUT = 200_000

_ns = {"hou": hou, "__name__": "__houdini_ai__"}
_token = secrets.token_hex(16)
_info_path = None
_blocked = []  # what the guard stopped during the current request


class _Blocked(hou.OperationFailed):
    pass


def _block(what):
    _blocked.append(what)
    raise _Blocked("houdini-ai: blocked %s (would open a modal dialog or window in the user's session)" % what)


class _WindowGuard(QtCore.QObject):
    """Every window shown during a request is shown without activation; modal ones are closed."""

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QtCore.QEvent.Polish and isinstance(obj, QtWidgets.QWidget) and obj.isWindow():
            obj.setAttribute(QtCore.Qt.WA_ShowWithoutActivating, True)
        elif t == QtCore.QEvent.Show and isinstance(obj, QtWidgets.QWidget) and obj.isWindow() \
                and obj.windowModality() != QtCore.Qt.NonModal:
            _blocked.append("modal window %r" % obj.windowTitle())
            QtCore.QTimer.singleShot(0, obj.reject if isinstance(obj, QtWidgets.QDialog) else obj.close)
        return False


_window_guard = _WindowGuard()


@contextlib.contextmanager
def _guard():
    saved = []

    def patch(owner, name, repl):
        saved.append((owner, name, getattr(owner, name)))
        setattr(owner, name, repl)

    # hou.ui dialogs / editors / floating windows.
    for name in dir(hou.ui):
        if (name.startswith(("display", "read", "select", "open", "show")) or name == "waitUntil") \
                and name not in ("readPythonShellHistoryFile", "selectionCallbacks"):
            patch(hou.ui, name, lambda *a, _n=name, **k: _block("hou.ui.%s()" % _n))

    # Flipbook is allowed only when it writes to disk (MPlay opens a window).
    fb = hou.SceneViewer.flipbook

    def flipbook(self, viewport=None, settings=None, open_dialog=False):
        if open_dialog or settings is None or settings.outputToMPlay():
            _block("flipbook to MPlay/dialog; use settings.outputToMPlay(False) + settings.output(path)")
        return fb(self, viewport, settings, open_dialog)

    patch(hou.SceneViewer, "flipbook", flipbook)

    # Loading/clearing with unsaved changes would pop the save prompt.
    load, clear = hou.hipFile.load, hou.hipFile.clear

    def hip_load(file_name, suppress_save_prompt=False, ignore_load_warnings=False):
        if not suppress_save_prompt and hou.hipFile.hasUnsavedChanges():
            _block("hipFile.load save prompt; save first or pass suppress_save_prompt=True (discards changes)")
        return load(file_name, suppress_save_prompt=True, ignore_load_warnings=ignore_load_warnings)

    def hip_clear(suppress_save_prompt=False):
        if not suppress_save_prompt and hou.hipFile.hasUnsavedChanges():
            _block("hipFile.clear save prompt; save first or pass suppress_save_prompt=True (discards changes)")
        return clear(suppress_save_prompt=True)

    patch(hou.hipFile, "load", hip_load)
    patch(hou.hipFile, "clear", hip_clear)

    app = QtWidgets.QApplication.instance()
    app.installEventFilter(_window_guard)
    try:
        yield
    finally:
        app.removeEventFilter(_window_guard)
        for owner, name, orig in reversed(saved):
            setattr(owner, name, orig)


def _exec(code, resp, key):
    tree = ast.parse(code, "<claude>")
    last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
    exec(compile(tree, "<claude>", "exec"), _ns)
    if last is not None:
        value = eval(compile(ast.Expression(last.value), "<claude>", "eval"), _ns)
        if value is not None:
            resp[key] = repr(value)[:MAX_OUTPUT]


def _run(code, evidence=None):
    """Run code as one undo step ("Claude"). With `evidence` (a probe): run code, then evidence,
    then undo the step so the scene is back to where it was."""
    del _blocked[:]
    out = io.StringIO()
    resp = {"ok": True}
    label = "Claude" if evidence is None else "Claude probe " + secrets.token_hex(4)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), _guard():
            try:
                with hou.undos.group(label):
                    _exec(code, resp, "result")
            except BaseException:  # SystemExit too: never let a request end the session
                resp = {"ok": False, "error": traceback.format_exc()[-MAX_OUTPUT:]}
            if evidence is not None:
                try:
                    _exec(evidence, resp, "evidence")
                except BaseException:
                    resp["evidence_error"] = traceback.format_exc()[-MAX_OUTPUT:]
                labels = hou.undos.undoLabels()
                if labels and labels[0] == label:
                    hou.undos.performUndo()
                    resp["reverted"] = True
                else:
                    resp["reverted"] = False
                    resp["revert_note"] = "top of undo stack is %r, not this probe; nothing undone" % (
                        labels[0] if labels else None)
    except BaseException:
        resp = {"ok": False, "error": traceback.format_exc()[-MAX_OUTPUT:]}
    resp["output"] = out.getvalue()[-MAX_OUTPUT:]
    if _blocked:
        resp["blocked"] = list(_blocked)
    return resp


def _handle(conn):
    with conn, conn.makefile("rwb") as f:
        try:
            req = json.loads(f.readline())
            if not hmac.compare_digest(str(req.get("token", "")), _token):
                resp = {"ok": False, "error": "bad token"}
            else:
                evidence = req.get("evidence")
                resp = hdefereval.executeInMainThreadWithResult(
                    _run, str(req.get("code", "")), None if evidence is None else str(evidence))
        except Exception:
            resp = {"ok": False, "error": traceback.format_exc()}
        f.write((json.dumps(resp) + "\n").encode())


def _serve(sock):
    while True:
        conn, _ = sock.accept()
        threading.Thread(target=_handle, args=(conn,), daemon=True).start()


def _remove_info():
    with contextlib.suppress(OSError):
        os.remove(_info_path)


def start():
    global _info_path
    if _info_path:
        return
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    threading.Thread(target=_serve, args=(sock,), daemon=True, name="houdini-ai-bridge").start()
    os.makedirs(SESSION_DIR, exist_ok=True)
    _info_path = os.path.join(SESSION_DIR, "%d.json" % os.getpid())
    info = {"pid": os.getpid(), "port": sock.getsockname()[1], "token": _token,
            "version": hou.applicationVersionString()}
    with open(_info_path + ".tmp", "w") as fp:
        json.dump(info, fp)
    os.replace(_info_path + ".tmp", _info_path)
    atexit.register(_remove_info)
    print("[houdini-ai] bridge listening on 127.0.0.1:%d" % info["port"])
