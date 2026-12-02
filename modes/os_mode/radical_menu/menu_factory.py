# menu_factory.py
from typing import List
from radical_menu.overlay_menu import RadialMenuItem

def get_contextual_menu_items(snapshot, controller) -> List[RadialMenuItem]:
    if snapshot.text_selected:
        return _text_selected_items(controller)

    if snapshot.caret_present and snapshot.clipboard_has_content:
        return _text_input_items(controller)

    mode_builders = {
        "PPT": _ppt_items,
        "BROWSER": _browser_items,
        "FILE": _file_items,
        "CODE": _code_items,
        "TERMINAL": _terminal_items,
    }
    builder = mode_builders.get(snapshot.mode, _default_items)
    return builder(controller)


def _text_selected_items(controller) -> List[RadialMenuItem]:
    return [
        RadialMenuItem("Copy", command=controller.copy, icon="📄"),
        RadialMenuItem("Cut", command=controller.cut, icon="✂"),
        RadialMenuItem("Search", command=controller.search_selection, icon="🔍"),
        RadialMenuItem("Delete", command=controller.delete_selection, icon="🗑", hover_color="#ef4444"),
    ]


def _text_input_items(controller) -> List[RadialMenuItem]:
    return [
        RadialMenuItem("Paste", command=controller.paste, icon="📋"),
        RadialMenuItem("Select All", command=controller.select_all, icon="⬚"),
        RadialMenuItem("Undo", command=controller.undo, icon="↩"),
        RadialMenuItem("Redo", command=controller.redo, icon="↪"),
    ]


def _ppt_items(controller) -> List[RadialMenuItem]:
    return [
        RadialMenuItem("Next", command=controller.right_slide, icon="➡"),
        RadialMenuItem("Prev", command=controller.left_slide, icon="⬅"),
        RadialMenuItem("Black Screen", command=lambda: __import__("pyautogui").press("b"), icon="⬛"),
        RadialMenuItem("End Show", command=controller.close_slide, icon="✕", hover_color="#ef4444"),
    ]


def _browser_items(controller) -> List[RadialMenuItem]:
    return [
        RadialMenuItem("New Tab", command=controller.new_tab, icon="➕"),
        RadialMenuItem("Close", command=controller.close_tab, icon="✕", hover_color="#ef4444"),
        RadialMenuItem("Back", command=controller.browser_back, icon="◀"),
        RadialMenuItem("Forward", command=controller.forward, icon="▶"),
        RadialMenuItem("Reload", command=controller.reload_page, icon="🔄"),
        RadialMenuItem("Bookmark", command=controller.bookmark_page, icon="⭐"),
    ]


def _file_items(controller) -> List[RadialMenuItem]:
    return [
        RadialMenuItem("New Folder", command=controller.new_folder, icon="📁"),
        RadialMenuItem("Rename", command=controller.rename_item, icon="✏"),
        RadialMenuItem("Delete", command=controller.delete_selection, icon="🗑", hover_color="#ef4444"),
        RadialMenuItem("Properties", command=controller.show_properties, icon="ℹ"),
        RadialMenuItem("Select All", command=controller.select_all, icon="⬚"),
    ]


def _code_items(controller) -> List[RadialMenuItem]:
    return [
        RadialMenuItem("Run", command=controller.run_code, icon="▶"),
        RadialMenuItem("Format", command=controller.format_document, icon="🧹"),
        RadialMenuItem("Comment", command=controller.toggle_comment, icon="💬"),
        RadialMenuItem("Split Editor", command=controller.split_editor, icon="▤"),
        RadialMenuItem("Save All", command=controller.save_all, icon="💾"),
    ]


def _terminal_items(controller) -> List[RadialMenuItem]:
    return [
        RadialMenuItem("Paste", command=controller.paste, icon="📋"),
        RadialMenuItem("Clear", command=controller.clear_terminal, icon="🧹"),
        RadialMenuItem("Interrupt", command=controller.terminal_interrupt, icon="⛔", hover_color="#ef4444"),
        RadialMenuItem("Exit", command=controller.exit_terminal, icon="✕"),
    ]


def _default_items(controller) -> List[RadialMenuItem]:
    return [
        RadialMenuItem("Close", command=controller.colaps, icon="✕", hover_color="#ef4444"),
        RadialMenuItem("Minimize", command=controller.minimize_window, icon="🗕"),
        RadialMenuItem("Switch", command=controller.next_window, icon="🗗"),
        RadialMenuItem("Copy", command=controller.copy, icon="📄"),
        RadialMenuItem("Paste", command=controller.paste, icon="📋"),
    ]