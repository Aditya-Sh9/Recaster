"""Local single-instance IPC over a named pipe.

* Pipe name is per user (hash of the user SID); the DACL grants access to the current user only
  (plus SYSTEM), PIPE_REJECT_REMOTE_CLIENTS blocks SMB clients, FILE_FLAG_FIRST_PIPE_INSTANCE
  stops another process from pre-creating ("squatting") the name for us.
* Messages are one small JSON object (<= 8 KB), strictly validated by the caller-supplied handler.
* Overlapped I/O with timeouts: a client that connects and never writes can't stall the server.
No network sockets are used.
"""
import json, hashlib, threading, logging

log = logging.getLogger("hc.ipc")
MAX_MSG = 8192


def _user_sid():
    import win32security, win32api, win32con
    tok = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        return win32security.GetTokenInformation(tok, win32security.TokenUser)[0]
    finally:
        tok.Close()


def pipe_name():
    import win32security
    sid = win32security.ConvertSidToStringSid(_user_sid())
    return r"\\.\pipe\Recaster-" + hashlib.sha256(sid.encode()).hexdigest()[:16]


def _security_attributes():
    import win32security, ntsecuritycon as nsc
    sa = win32security.SECURITY_ATTRIBUTES()
    sd = win32security.SECURITY_DESCRIPTOR()
    dacl = win32security.ACL()
    dacl.AddAccessAllowedAce(win32security.ACL_REVISION, nsc.GENERIC_ALL, _user_sid())
    dacl.AddAccessAllowedAce(win32security.ACL_REVISION, nsc.GENERIC_ALL,
                             win32security.CreateWellKnownSid(win32security.WinLocalSystemSid))
    sd.SetSecurityDescriptorDacl(1, dacl, 0)
    sa.SECURITY_DESCRIPTOR = sd
    sa.bInheritHandle = False
    return sa


def send(msg, timeout_ms=300):
    """Client: deliver one JSON message. Returns True if a server took it."""
    import win32file, win32pipe, pywintypes, winerror
    name = pipe_name()
    data = json.dumps(msg).encode("utf-8") + b"\n"
    if len(data) > MAX_MSG:
        return False
    try:
        win32pipe.WaitNamedPipe(name, timeout_ms)
    except pywintypes.error:
        return False
    try:
        h = win32file.CreateFile(name, win32file.GENERIC_WRITE, 0, None, win32file.OPEN_EXISTING,
                                 0x00100000 | 0x00010000, None)  # SECURITY_SQOS_PRESENT|SECURITY_IDENTIFICATION
    except pywintypes.error as e:
        if e.winerror in (winerror.ERROR_PIPE_BUSY, winerror.ERROR_FILE_NOT_FOUND):
            return False
        raise
    try:
        win32file.WriteFile(h, data)
        win32file.FlushFileBuffers(h)
        return True
    except pywintypes.error:
        return False
    finally:
        h.Close()


class Server:
    """Background thread accepting one client at a time; calls on_message(dict) for each valid JSON object."""

    def __init__(self, on_message):
        self.on_message = on_message
        self._stop = threading.Event()
        self._wake = None
        self._first = True
        self.ok = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="ipc")
        self.thread.start()

    def _make_pipe(self, name, sa):
        import win32pipe, win32file
        mode = win32file.FILE_FLAG_OVERLAPPED | win32pipe.PIPE_ACCESS_INBOUND
        if self._first:
            mode |= 0x00080000  # FILE_FLAG_FIRST_PIPE_INSTANCE
        h = win32pipe.CreateNamedPipe(name, mode,
                                      win32pipe.PIPE_TYPE_BYTE | win32pipe.PIPE_READMODE_BYTE | win32pipe.PIPE_WAIT |
                                      0x00000008,  # PIPE_REJECT_REMOTE_CLIENTS
                                      1, 0, MAX_MSG, 0, sa)
        self._first = False
        return h

    def _run(self):
        import win32pipe, win32file, win32event, pywintypes, winerror
        try:
            name, sa = pipe_name(), _security_attributes()
            self._wake = win32event.CreateEvent(None, True, False, None)
        except Exception:
            log.error("ipc init failed", exc_info=True)
            return
        while not self._stop.is_set():
            try:
                h = self._make_pipe(name, sa)
            except pywintypes.error:
                log.error("ipc: cannot create pipe", exc_info=True)
                return
            self.ok.set()
            try:
                ov = pywintypes.OVERLAPPED()
                ov.hEvent = win32event.CreateEvent(None, True, False, None)
                try:
                    rc = win32pipe.ConnectNamedPipe(h, ov)
                except pywintypes.error as e:
                    rc = e.winerror
                if rc == winerror.ERROR_IO_PENDING:
                    r = win32event.WaitForMultipleObjects([ov.hEvent, self._wake], False, win32event.INFINITE)
                    if r != win32event.WAIT_OBJECT_0:
                        win32file.CancelIo(h)
                        continue
                elif rc not in (0, winerror.ERROR_PIPE_CONNECTED):
                    continue
                buf = self._read_all(h)
                if buf is not None:
                    self._dispatch(buf)
            except Exception:
                log.error("ipc loop error", exc_info=True)
            finally:
                try:
                    win32pipe.DisconnectNamedPipe(h)
                except Exception:
                    pass
                h.Close()

    def _read_all(self, h, timeout_ms=2000):
        import win32file, win32event, pywintypes, winerror
        data = b""
        ov = pywintypes.OVERLAPPED()
        ov.hEvent = win32event.CreateEvent(None, True, False, None)
        while len(data) <= MAX_MSG and not data.endswith(b"\n"):
            buf = win32file.AllocateReadBuffer(MAX_MSG + 1 - len(data))
            win32event.ResetEvent(ov.hEvent)
            try:
                win32file.ReadFile(h, buf, ov)
            except pywintypes.error as e:
                if e.winerror == winerror.ERROR_BROKEN_PIPE:
                    break
                if e.winerror != winerror.ERROR_IO_PENDING:
                    return None
            if win32event.WaitForSingleObject(ov.hEvent, timeout_ms) != win32event.WAIT_OBJECT_0:
                win32file.CancelIo(h)
                return None
            try:
                n = win32file.GetOverlappedResult(h, ov, False)
            except pywintypes.error as e:
                if e.winerror == winerror.ERROR_BROKEN_PIPE:
                    break
                return None
            if n == 0:
                break
            data += bytes(buf[:n])
        if len(data) > MAX_MSG:
            log.error("ipc: oversized message dropped")
            return None
        return data

    def _dispatch(self, raw):
        try:
            msg = json.loads(raw.decode("utf-8").strip())
        except (UnicodeDecodeError, ValueError):
            log.error("ipc: malformed message dropped")
            return
        if not isinstance(msg, dict):
            return
        try:
            self.on_message(msg)
        except Exception:
            log.error("ipc handler error", exc_info=True)

    def stop(self):
        self._stop.set()
        if self._wake:
            import win32event
            win32event.SetEvent(self._wake)
