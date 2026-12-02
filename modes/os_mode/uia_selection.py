import uiautomation as auto


def get_selected_text_length() -> int:
    """Ask UI Automation directly whether the focused control has a
    live text selection. Works across native controls, Word, and most
    UIA-compliant apps — unlike the WinEvent hook, this doesn't depend
    on the app choosing to fire a selection-changed event."""
    try:
        focused = auto.GetFocusedControl()
        if focused is None:
            return 0
        text_pattern = focused.GetTextPattern()
        if text_pattern is None:
            return 0
        selections = text_pattern.GetSelection()
        if not selections:
            return 0
        return sum(len(r.GetText(-1)) for r in selections)
    except Exception:
        return 0


_EDITABLE_CONTROL_TYPES = {
    auto.ControlType.EditControl,
    auto.ControlType.DocumentControl,
}


def inspect_focused_editable() -> tuple:
    """
    Checks whether the currently focused UIA control is an editable text field.
    Returns (is_editable: bool, is_password: bool).
    R5/R10: NEVER reads or stores field text contents; checks IsPassword first.
    """
    try:
        focused = auto.GetFocusedControl()
        if focused is None:
            return False, False

        # 1. Password guard (R5 & R10): never auto-start on password fields
        try:
            if focused.IsPassword:
                return False, True
        except Exception:
            pass

        try:
            if not focused.IsEnabled:
                return False, False
        except Exception:
            pass

        ctype = focused.ControlType
        # Check ValuePattern.IsReadOnly when available (address bars, search boxes, Edit controls)
        vp = None
        try:
            vp = focused.GetValuePattern()
        except Exception:
            vp = None

        if vp is not None:
            try:
                if vp.IsReadOnly:
                    return False, False
            except Exception:
                pass
            if ctype in (auto.ControlType.EditControl, auto.ControlType.ComboBoxControl):
                return True, False

        if ctype in _EDITABLE_CONTROL_TYPES:
            # Verify DocumentControl isn't a read-only webpage body unless editable
            if ctype == auto.ControlType.DocumentControl:
                try:
                    tp = focused.GetTextPattern()
                    if tp is None:
                        return False, False
                    # Heuristic: editable documents/fields usually also expose ValuePattern or IsKeyboardFocusable
                    if vp is not None:
                        return True, False
                    # Notepad / WordPad / rich editors expose DocumentControl + Edit/Scroll; avoid read-only Chrome page bodies
                    cls = (focused.ClassName or "").lower()
                    if "chrome_renderwidgethosthwnd" in cls:
                        return False, False
                except Exception:
                    return False, False
            return True, False

        # Fallback: custom text box exposing TextPattern + ValuePattern (not read-only)
        if vp is not None:
            try:
                if not vp.IsReadOnly and focused.GetTextPattern() is not None:
                    return True, False
            except Exception:
                pass

        return False, False
    except Exception:
        return False, False


def focused_supports_text_edit() -> bool:
    """Fallback caret proxy for apps (VS Code, Electron) that don't
    expose a real Win32 caret via GetGUIThreadInfo."""
    try:
        focused = auto.GetFocusedControl()
        if focused is None:
            return False
        if getattr(focused, "IsPassword", False):
            return False
        return focused.GetTextPattern() is not None
    except Exception:
        return False