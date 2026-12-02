import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
import socketio
from dotenv import load_dotenv

import os_config as config
import feedback_overlay
from connection_ui import show_connection_request, show_file_receive_request
from status_ui import show_failure, show_success

load_dotenv()

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]")
_FORBIDDEN_EXTS = (
    ".exe", ".bat", ".cmd", ".sh", ".vbs", ".ps1", ".msi", ".scr", ".com", ".pif", ".jar"
)


def _format_size(num_bytes: int) -> str:
    if num_bytes is None or num_bytes < 0:
        return "Unknown size"
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024.0:.1f} KB"
    return f"{num_bytes / (1024.0 * 1024.0):.2f} MB"


def _sanitize_filename(raw_name: str) -> str:
    """R10: Strict filename sanitization preventing path traversal and executable drops."""
    base = os.path.basename(str(raw_name or "").strip().replace("\\", "/"))
    base = _SAFE_FILENAME_RE.sub("_", base).lstrip(".")
    if not base or ".." in base:
        base = "received_file.bin"
    if base.lower().endswith(_FORBIDDEN_EXTS):
        return ""
    if not base.startswith("received_"):
        base = f"received_{base}"
    return base[:120]


def _resolve_broker_url() -> str:
    url = (getattr(config, "broker_url", "") or os.getenv("VC_SERVER_URL") or "").strip().rstrip("/")
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http", "wss", "ws") or not parsed.netloc:
        print("[P2P] WARNING: Invalid broker URL format; networking disabled.")
        return ""
    is_local = parsed.hostname in ("localhost", "127.0.0.1")
    if getattr(config, "p2p_require_tls", True) and parsed.scheme not in ("https", "wss") and not is_local:
        print("[P2P] SECURITY: Broker URL rejected because TLS (https/wss) is required by config.")
        return ""
    return url


class P2PManager:
    def __init__(self, username="GestureUser"):
        self.username = str(username)[:32]
        self.sio = socketio.Client(reconnection=True, reconnection_attempts=3)
        self.my_key = None
        self.peer_username = None
        self.peer_key = None
        self.is_connected_to_peer = False
        self.status = "Standby"
        self._last_action_ts = 0.0

        self.sio.on("connect", self._on_connect)
        self.sio.on("disconnect", self._on_disconnect)
        self.sio.on("connection_request", self._on_connection_request)
        self.sio.on("peer_info", self._on_peer_info)
        self.sio.on("connection_rejected", self._handle_rejection)
        self.sio.on("file_ready", self._on_file_ready)
        self.sio.on("error_message", self._on_error_message)
        self.sio.on("force_re_register", self._on_force_re_register)
        self.sio.on("registration_success", self._handle_reg_success)

    def _rate_limited(self) -> bool:
        now = time.time()
        min_gap = float(getattr(config, "p2p_rate_limit_s", 2.0))
        if (now - self._last_action_ts) < min_gap:
            return True
        self._last_action_ts = now
        return False

    def _is_allowed_peer(self, key: str, username: str = "") -> bool:
        allowlist = getattr(config, "p2p_allowlist", []) or []
        if not allowlist:
            return True
        return (key in allowlist) or (username in allowlist)

    def update_status(self, new_status: str, ok: bool = True):
        self.status = new_status
        feedback_overlay.set_status("net", new_status[:22], ok)
        print(f"[P2P] Status: {self.status}")

    def _handle_rejection(self, data):
        self.update_status("Failed: Peer Rejected", ok=False)
        show_failure("Failed: Peer Rejected")

    def _handle_reg_success(self, data):
        self.update_status(f"Ready (Key: {self.my_key})", ok=True)

    def _on_error_message(self, data):
        reason = str((data or {}).get("message", "Server error"))[:40]
        self.update_status(f"Failed: {reason}", ok=False)
        show_failure(f"Failed: {reason}")

    def _on_force_re_register(self, data):
        self.update_status("Connecting (Re-registering)...", ok=False)
        self._register_with_server()
        if self.my_key and self.sio.connected:
            self.sio.emit("store_info", {"connection_key": self.my_key})

    def _on_connect(self):
        self.update_status("Connected to Broker", ok=True)
        if self.my_key:
            self.sio.emit("store_info", {"connection_key": self.my_key})

    def _on_disconnect(self):
        self.is_connected_to_peer = False
        self.peer_key = None
        self.peer_username = None
        self.update_status("Disconnected", ok=False)
        feedback_overlay.show_action("P2P Disconnected", "warn")

    def start(self):
        server_url = _resolve_broker_url()
        if not server_url:
            self.update_status("Offline (No Broker URL)", ok=False)
            return
        self.update_status("Connecting...", ok=False)
        self._register_with_server(server_url)
        if self.my_key:
            try:
                self.sio.connect(server_url, wait_timeout=10)
            except Exception:
                self.update_status("Failed: Broker Unreachable", ok=False)

    def _register_with_server(self, server_url=None):
        server_url = server_url or _resolve_broker_url()
        if not server_url:
            return
        try:
            response = requests.post(
                f"{server_url}/register",
                json={"username": self.username},
                timeout=8,
            )
            if response.status_code == 200:
                self.my_key = str(response.json().get("connection_key", ""))[:32]
                self.update_status(f"Key: {self.my_key}", ok=True)
            else:
                self.update_status(f"Failed: HTTP {response.status_code}", ok=False)
        except requests.exceptions.RequestException:
            self.update_status("Failed: Server Offline", ok=False)

    def _on_connection_request(self, data):
        if not isinstance(data, dict):
            return
        from_user = str(data.get("from_username", "Unknown"))[:32]
        from_key = str(data.get("from_key", ""))[:32]
        if not from_key:
            return
        if not self._is_allowed_peer(from_key, from_user):
            self.update_status("Blocked unlisted peer", ok=False)
            self.sio.emit(
                "connection_response",
                {"initiator_key": from_key, "target_key": self.my_key, "accepted": False},
            )
            return

        self.update_status(f"Peer found: {from_user}", ok=True)
        feedback_overlay.show_action(f"Peer Request: {from_user}", "info")

        def response_callback(accepted):
            if not accepted:
                self.update_status("Declined peer request", ok=False)
            self.sio.emit(
                "connection_response",
                {"initiator_key": from_key, "target_key": self.my_key, "accepted": bool(accepted)},
            )

        show_connection_request(from_user, response_callback)

    def _on_peer_info(self, data):
        if not isinstance(data, dict):
            return
        self.peer_username = str(data.get("peer_username", "Peer"))[:32]
        self.peer_key = str(data.get("peer_key", ""))[:32]
        self.is_connected_to_peer = True
        self.update_status(f"Peer: {self.peer_username}", ok=True)
        show_success(f"Connected: {self.peer_username}")

    def initiate_connection(self, target_key):
        clean_key = str(target_key or "").strip()[:32]
        if not clean_key:
            return
        if self._rate_limited():
            show_failure("Rate limited — wait a moment")
            return
        if not self.sio.connected:
            self.update_status("Failed: Not connected", ok=False)
            show_failure("Failed: Broker Offline")
            return
        self.update_status(f"Waiting for accept ({clean_key})...", ok=False)
        feedback_overlay.show_action("Waiting for accept...", "info")
        self.sio.emit(
            "request_connection",
            {
                "initiator_username": self.username,
                "initiator_key": self.my_key,
                "target_key": clean_key,
            },
        )

    def send_file_to_peer(self, local_path):
        if not self.is_connected_to_peer or not self.peer_key:
            self.update_status("Failed: No peer connected", ok=False)
            show_failure("Failed: No Peer Connected")
            return
        if self._rate_limited():
            show_failure("Rate limited — wait a moment")
            return

        server_url = _resolve_broker_url()
        if not server_url:
            show_failure("Failed: No Broker URL")
            return

        def task():
            try:
                if not os.path.isfile(local_path):
                    self.update_status("Failed: File not found", ok=False)
                    show_failure("Failed: File Not Found")
                    return

                file_size = os.path.getsize(local_path)
                max_bytes = int(getattr(config, "max_send_mb", 150)) * 1024 * 1024
                if file_size > max_bytes:
                    self.update_status("Failed: File exceeds size limit", ok=False)
                    show_failure("Failed: File Too Large")
                    return

                disp_name = os.path.basename(local_path)[:28]
                size_str = _format_size(file_size)
                self.update_status(f"Sending {disp_name} ({size_str})...", ok=True)
                feedback_overlay.show_action(f"Sending {disp_name} ({size_str})", "info")
                feedback_overlay.show_progress(f"Sending {disp_name}", 0.25)

                with open(local_path, "rb") as f:
                    response = requests.post(
                        f"{server_url}/upload",
                        files={"file": (os.path.basename(local_path), f)},
                        timeout=60,
                    )

                feedback_overlay.show_progress(f"Sending {disp_name}", 0.85)
                if response.status_code == 200:
                    filename = response.json().get("filename", os.path.basename(local_path))
                    self.sio.emit(
                        "file_ready",
                        {
                            "filename": filename,
                            "filesize": file_size,
                            "from_username": self.username,
                            "target_key": self.peer_key,
                        },
                    )
                    feedback_overlay.show_progress("", 0.0)
                    self.update_status(f"Sent {disp_name} ({size_str})", ok=True)
                    show_success(f"Sent {disp_name} ({size_str})")
                else:
                    feedback_overlay.show_progress("", 0.0)
                    self.update_status(f"Failed: Upload HTTP {response.status_code}", ok=False)
                    show_failure(f"Failed: Upload HTTP {response.status_code}")
            except Exception as e:
                feedback_overlay.show_progress("", 0.0)
                self.update_status("Failed: Upload error", ok=False)
                show_failure("Failed: Upload Error")
                print(f"[P2P] Upload error: {e}")

        threading.Thread(target=task, daemon=True).start()

    def _on_file_ready(self, data):
        if not isinstance(data, dict):
            return
        raw_filename = data.get("filename", "")
        clean_name = _sanitize_filename(raw_filename)
        if not clean_name:
            self.update_status("Failed: Blocked unsafe file type", ok=False)
            show_failure("Blocked Unsafe File Type")
            return

        reported_size = data.get("filesize")
        max_bytes = int(getattr(config, "max_receive_mb", 150)) * 1024 * 1024
        if isinstance(reported_size, (int, float)) and reported_size > max_bytes:
            self.update_status("Failed: Incoming file too large", ok=False)
            show_failure("Rejected: File Too Large")
            return

        size_str = _format_size(int(reported_size)) if isinstance(reported_size, (int, float)) else "Unknown size"
        sender = str(data.get("from_username") or self.peer_username or "Peer")[:32]

        self.update_status(f"Incoming: {clean_name} ({size_str})", ok=True)
        feedback_overlay.show_action(f"Incoming: {clean_name}", "info")

        def _on_receiver_decision(accepted: bool):
            if not accepted:
                self.update_status("Transfer declined", ok=False)
                feedback_overlay.show_action("File Declined", "warn")
                return
            self._download_confirmed_file(raw_filename, clean_name, reported_size, max_bytes)

        # R3 & R10: Receiver must confirm before accepting/downloading the file
        show_file_receive_request(clean_name, size_str, sender, _on_receiver_decision)

    def _download_confirmed_file(self, server_filename: str, clean_name: str, reported_size, max_bytes: int):
        server_url = _resolve_broker_url()
        if not server_url:
            show_failure("Failed: No Broker URL")
            return

        try:
            recv_dir = Path(getattr(config, "receive_dir", str(Path.home() / "Downloads" / "UniversalController"))).expanduser().resolve()
            recv_dir.mkdir(parents=True, exist_ok=True)
            local_path = (recv_dir / clean_name).resolve()

            # Path traversal guard: ensure target stays strictly inside recv_dir
            if recv_dir not in local_path.parents:
                self.update_status("Failed: Invalid target path", ok=False)
                show_failure("Security: Invalid Path")
                return

            safe_server_file = os.path.basename(str(server_filename))
            url = f"{server_url}/download/{safe_server_file}"
            self.update_status(f"Receiving {clean_name}...", ok=True)

            with requests.get(url, stream=True, timeout=30) as response:
                if response.status_code != 200:
                    self.update_status(f"Failed: HTTP {response.status_code}", ok=False)
                    show_failure(f"Failed: HTTP {response.status_code}")
                    return

                cl_header = response.headers.get("Content-Length")
                total_expected = int(cl_header) if (cl_header and cl_header.isdigit()) else (
                    int(reported_size) if isinstance(reported_size, (int, float)) else 0
                )
                if total_expected > max_bytes:
                    self.update_status("Failed: File exceeds size limit", ok=False)
                    show_failure("Failed: File Too Large")
                    return

                bytes_read = 0
                with open(local_path, "wb") as f:
                    for chunk in response.iter_content(chunk_size=65536):
                        if not chunk:
                            continue
                        bytes_read += len(chunk)
                        if bytes_read > max_bytes:
                            f.close()
                            try:
                                local_path.unlink(missing_ok=True)
                            except Exception:
                                pass
                            feedback_overlay.show_progress("", 0.0)
                            self.update_status("Failed: Size limit exceeded", ok=False)
                            show_failure("Aborted: File Too Large")
                            return
                        f.write(chunk)
                        if total_expected > 0:
                            feedback_overlay.show_progress(
                                f"Receiving {clean_name[:16]}",
                                min(1.0, bytes_read / total_expected),
                            )

            feedback_overlay.show_progress("", 0.0)
            final_size = _format_size(bytes_read)
            # R10: Never auto-open or execute received files (os.startfile removed)
            self.update_status(f"Received {clean_name} ({final_size})", ok=True)
            show_success(f"Received {clean_name} ({final_size})")
        except requests.exceptions.RequestException:
            feedback_overlay.show_progress("", 0.0)
            self.update_status("Failed: Network error", ok=False)
            show_failure("Failed: Network Error")
        except Exception as e:
            feedback_overlay.show_progress("", 0.0)
            self.update_status("Failed: System error", ok=False)
            show_failure("Failed: System Error")
            print(f"[P2P] Download error: {e}")