import threading
import tkinter as tk
import feedback_overlay


def _get_root():
    return tk._default_root


def prompt_for_connection_key():
    """Thread-safe non-blocking Toplevel prompt on the main Tk root."""
    root = _get_root()
    if root is None:
        return None

    done = threading.Event()
    result = {"key": None}

    def _build():
        win = tk.Toplevel(root)
        win.title("Connect to Peer")
        win.configure(bg="#0f172a")
        win.geometry("360x160")
        win.resizable(False, False)
        win.attributes("-topmost", True)

        tk.Label(
            win, text="Enter Peer Connection Key:", bg="#0f172a", fg="#f8fafc",
            font=("Segoe UI", 10, "bold")
        ).pack(padx=16, pady=(16, 8), anchor="w")

        entry = tk.Entry(
            win, bg="#1e293b", fg="#38bdf8", insertbackground="#ffffff",
            relief=tk.FLAT, font=("Consolas", 11)
        )
        entry.pack(fill=tk.X, padx=16, pady=4, ipady=5)
        entry.focus_set()

        btn_row = tk.Frame(win, bg="#0f172a")
        btn_row.pack(fill=tk.X, padx=16, pady=(14, 10))

        def _submit(event=None):
            result["key"] = entry.get().strip() or None
            win.destroy()
            done.set()

        def _cancel():
            result["key"] = None
            win.destroy()
            done.set()

        win.protocol("WM_DELETE_WINDOW", _cancel)
        entry.bind("<Return>", _submit)

        tk.Button(
            btn_row, text="Connect", bg="#2563eb", fg="#ffffff",
            relief=tk.FLAT, font=("Segoe UI", 9, "bold"), padx=14, pady=5,
            command=_submit
        ).pack(side=tk.RIGHT, padx=(6, 0))
        tk.Button(
            btn_row, text="Cancel", bg="#334155", fg="#cbd5e1",
            relief=tk.FLAT, font=("Segoe UI", 9), padx=14, pady=5,
            command=_cancel
        ).pack(side=tk.RIGHT)

    feedback_overlay.run_on_tk_thread(_build)
    done.wait(timeout=60.0)
    return result["key"]


def _show_yes_no_toplevel(title: str, body: str, callback):
    root = _get_root()
    if root is None:
        callback(False)
        return

    def _build():
        win = tk.Toplevel(root)
        win.title(title)
        win.configure(bg="#0f172a")
        win.geometry("400x175")
        win.resizable(False, False)
        win.attributes("-topmost", True)

        tk.Label(
            win, text=body, bg="#0f172a", fg="#f8fafc",
            font=("Segoe UI", 10), justify=tk.LEFT, wraplength=365
        ).pack(padx=16, pady=(18, 12), anchor="w")

        btn_row = tk.Frame(win, bg="#0f172a")
        btn_row.pack(fill=tk.X, padx=16, pady=(10, 12), side=tk.BOTTOM)

        def _decide(accepted: bool):
            try:
                win.destroy()
            except Exception:
                pass
            threading.Thread(target=callback, args=(accepted,), daemon=True).start()

        win.protocol("WM_DELETE_WINDOW", lambda: _decide(False))

        tk.Button(
            btn_row, text="Accept", bg="#16a34a", fg="#ffffff",
            relief=tk.FLAT, font=("Segoe UI", 9, "bold"), padx=16, pady=6,
            command=lambda: _decide(True)
        ).pack(side=tk.RIGHT, padx=(8, 0))
        tk.Button(
            btn_row, text="Decline", bg="#dc2626", fg="#ffffff",
            relief=tk.FLAT, font=("Segoe UI", 9, "bold"), padx=16, pady=6,
            command=lambda: _decide(False)
        ).pack(side=tk.RIGHT)

    feedback_overlay.run_on_tk_thread(_build)


def show_connection_request(username, callback):
    """Shows a non-blocking Accept/Decline dialog on tk_root for an incoming peer."""
    safe_user = str(username or "Unknown")[:40]
    _show_yes_no_toplevel(
        "Incoming P2P Connection",
        f"Peer '{safe_user}' wants to connect with you.\n\nAccept connection?",
        callback,
    )


def show_file_receive_request(filename: str, size_str: str, peer_username: str, callback):
    """R3 & R10: Receiver must confirm before an incoming file is accepted/downloaded."""
    safe_file = str(filename or "file")[:50]
    safe_peer = str(peer_username or "Peer")[:40]
    _show_yes_no_toplevel(
        "Incoming File Transfer",
        f"From: {safe_peer}\nFile: {safe_file}\nSize: {size_str}\n\nAccept and save to receive folder?",
        callback,
    )