import ctypes
import threading
from ctypes import wintypes

user32 = ctypes.windll.user32
ole32 = ctypes.windll.ole32


EVENT_OBJECT_TEXTSELECTIONCHANGED = 0x8014
WINEVENT_OUTOFCONTEXT = 0x0000

WinEventProcType = ctypes.WINFUNCTYPE(
    None,
    wintypes.HANDLE,   # hWinEventHook
    wintypes.DWORD,    # event
    wintypes.HWND,     # hwnd
    wintypes.LONG,     # idObject
    wintypes.LONG,     # idChild
    wintypes.DWORD,    # idEventThread
    wintypes.DWORD,    # dwmsEventTime
)


ole32.CoInitialize.argtypes = [ctypes.c_void_p]
ole32.CoInitialize.restype = ctypes.c_long

user32.SetWinEventHook.argtypes = [
    wintypes.UINT, wintypes.UINT, wintypes.HMODULE,
    WinEventProcType, wintypes.DWORD, wintypes.DWORD, wintypes.UINT
]
user32.SetWinEventHook.restype = wintypes.HANDLE

user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = wintypes.BOOL

class SelectionWatcher:

    def __init__(self):
        self.text_selected = False
        self._thread = None
        self._callback = WinEventProcType(self._on_event)
        self._hook = None

    def _on_event(self, hWinEventHook, event, hwnd, idObject, idChild,
                  idEventThread, dwmsEventTime):
        if event == EVENT_OBJECT_TEXTSELECTIONCHANGED:
            self.text_selected = True

    def _run(self):
        try:
            ole32.CoInitialize(None)
            self._hook = user32.SetWinEventHook(
                EVENT_OBJECT_TEXTSELECTIONCHANGED,
                EVENT_OBJECT_TEXTSELECTIONCHANGED,
                0,
                self._callback,
                0, 0,
                WINEVENT_OUTOFCONTEXT,
            )
            if not self._hook:
                print("❌ SetWinEventHook failed to register")
            else:
                print("✅ WinEventHook registered")

            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), 0, 0, 0) != 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as e:
            import traceback
            print(f"❌ SelectionWatcher thread crashed: {e}")
            traceback.print_exc()

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def consume_selection_flag(self):
        """
        Call after a COPY fires to reset — selection stays 'true' until
        the user selects something new, otherwise every OPEN after a
        copy would re-trigger COPY instead of falling through to PASTE.
        """
        self.text_selected = False