import ctypes

PUL = ctypes.POINTER(ctypes.c_ulong)


class KeyBdInput(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort),
                ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong),
                ("dwExtraInfo", PUL)]


class HardwareInput(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_ulong),
                ("wParamL", ctypes.c_short),
                ("wParamH", ctypes.c_ushort)]


class MouseInput(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long),
                ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong),
                ("dwExtraInfo", PUL)]


class Input_I(ctypes.Union):
    _fields_ = [("ki", KeyBdInput),
                ("mi", MouseInput),
                ("hi", HardwareInput)]


class Input(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong),
                ("ii", Input_I)]


INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
VK_RETURN = 0x0D
VK_CONTROL = 0x11
VK_C = 0x43
VK_V = 0x56

user32 = ctypes.windll.user32
user32.SendInput.argtypes = [ctypes.c_uint, ctypes.POINTER(Input), ctypes.c_int]
user32.SendInput.restype = ctypes.c_uint


def _send_key_event(vk, key_up=False):
    extra = ctypes.c_ulong(0)
    ii_ = Input_I()
    flags = KEYEVENTF_KEYUP if key_up else 0
    ii_.ki = KeyBdInput(vk, 0, flags, 0, ctypes.pointer(extra))
    x = Input(INPUT_KEYBOARD, ii_)
    user32.SendInput(1, ctypes.pointer(x), ctypes.sizeof(x))


def send_key(vk):
    """Single key press/release via SendInput."""
    _send_key_event(vk, False)
    _send_key_event(vk, True)


def send_ctrl_combo(vk):
    """Ctrl+<vk> via SendInput — bypasses keybd_event interception."""
    _send_key_event(VK_CONTROL, False)
    _send_key_event(vk, False)
    _send_key_event(vk, True)
    _send_key_event(VK_CONTROL, True)