"""
AudioGrab GUI — CustomTkinter, dark premium design.
"""

import subprocess
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Optional

import customtkinter as ctk

from downloader import DownloadItem, DownloadManager, Status

# ─── Palette ────────────────────────────────────────────────────────────────
BG       = "#0d0d18"
BG2      = "#13131f"
BG3      = "#1a1a2e"
CARD     = "#161625"
CARD_HOV = "#1e1e30"
ACCENT   = "#00d4aa"
ACCENT2  = "#00b894"
TEXT1    = "#f0f0f8"
TEXT2    = "#8888aa"
TEXT3    = "#555570"
SUCCESS  = "#00cec9"
ERROR    = "#ff6b6b"
WARNING  = "#fdcb6e"
BORDER   = "#252540"

# ─── Status color map ────────────────────────────────────────────────────────
STATUS_COLOR = {
    Status.QUEUED:      TEXT2,
    Status.DOWNLOADING: ACCENT,
    Status.PROCESSING:  WARNING,
    Status.RETRYING:    WARNING,
    Status.COMPLETED:   SUCCESS,
    Status.FAILED:      ERROR,
    Status.CANCELLED:   TEXT3,
}

STATUS_LABEL = {
    Status.QUEUED:      "Queued",
    Status.DOWNLOADING: "Downloading",
    Status.PROCESSING:  "Converting",
    Status.RETRYING:    "Retrying",
    Status.COMPLETED:   "Completed",
    Status.FAILED:      "Failed",
    Status.CANCELLED:   "Cancelled",
}


# ─── DownloadCard ────────────────────────────────────────────────────────────
class DownloadCard(ctk.CTkFrame):
    def __init__(self, master, item: DownloadItem, on_cancel, on_open_folder, on_retry=None, **kw):
        super().__init__(
            master,
            fg_color=CARD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER,
            **kw,
        )
        self.item_id       = item.id
        self._on_cancel    = on_cancel
        self._on_open      = on_open_folder
        self._on_retry     = on_retry
        self._last_status  = None

        self.grid_columnconfigure(0, weight=1)

        # ── Row 0: icon + title + action button ─────────────────────────────
        row0 = ctk.CTkFrame(self, fg_color="transparent")
        row0.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 2))
        row0.grid_columnconfigure(1, weight=1)

        self.icon_lbl = ctk.CTkLabel(
            row0, text="♪", font=ctk.CTkFont(size=18, weight="bold"),
            text_color=ACCENT, width=24
        )
        self.icon_lbl.grid(row=0, column=0, padx=(0, 8))

        self.title_lbl = ctk.CTkLabel(
            row0, text=item.title,
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=TEXT1, anchor="w", justify="left"
        )
        self.title_lbl.grid(row=0, column=1, sticky="ew")

        self.retry_btn = ctk.CTkButton(
            row0, text="↻ Retry", width=60, height=26,
            font=ctk.CTkFont(size=10, weight="bold"),
            fg_color=BG3, hover_color=BORDER,
            text_color=ACCENT, corner_radius=6,
            command=lambda: self._on_retry(item.id) if self._on_retry else None,
        )
        # Hidden until the item actually fails — gridded in update_card()

        self.action_btn = ctk.CTkButton(
            row0, text="✕", width=26, height=26,
            font=ctk.CTkFont(size=11),
            fg_color="transparent", hover_color=BG3,
            text_color=TEXT3, corner_radius=6,
            command=lambda: self._on_cancel(item.id)
        )
        self.action_btn.grid(row=0, column=3, padx=(6, 0))

        # ── Row 1: URL (truncated, clickable — opens the source page) ────────
        self.url_lbl = ctk.CTkLabel(
            self,
            text=self._truncate(item.url, 70),
            font=ctk.CTkFont(size=10, underline=True),
            text_color=TEXT3, anchor="w", cursor="hand2",
        )
        self.url_lbl.grid(row=1, column=0, sticky="w", padx=46, pady=0)
        self._full_url = item.url
        self.url_lbl.bind("<Button-1>", lambda e: self._open_url())
        self.url_lbl.bind("<Enter>", lambda e: self.url_lbl.configure(text_color=ACCENT))
        self.url_lbl.bind("<Leave>", lambda e: self.url_lbl.configure(text_color=TEXT3))

        # ── Row 2: Progress bar ──────────────────────────────────────────────
        self.progress = ctk.CTkProgressBar(
            self, height=5, corner_radius=3,
            fg_color=BG3, progress_color=ACCENT
        )
        self.progress.set(0)
        self.progress.grid(row=2, column=0, sticky="ew", padx=14, pady=(8, 4))

        # ── Row 3: status info ───────────────────────────────────────────────
        row3 = ctk.CTkFrame(self, fg_color="transparent")
        row3.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 12))
        row3.grid_columnconfigure(0, weight=1)

        self.status_lbl = ctk.CTkLabel(
            row3, text="",
            font=ctk.CTkFont(size=10),
            text_color=TEXT2, anchor="w"
        )
        self.status_lbl.grid(row=0, column=0, sticky="w")

        self.detail_lbl = ctk.CTkLabel(
            row3, text="",
            font=ctk.CTkFont(size=10),
            text_color=TEXT3, anchor="e"
        )
        self.detail_lbl.grid(row=0, column=1, sticky="e")

        self.update_card(item)

    def _open_url(self):
        if self._full_url:
            try:
                webbrowser.open(self._full_url, new=2)
            except Exception:
                pass

    # ── Update ────────────────────────────────────────────────────────────────
    def update_card(self, item: DownloadItem):
        color = STATUS_COLOR.get(item.status, TEXT2)

        self.title_lbl.configure(text=self._truncate(item.title, 55))
        self.progress.set(item.progress / 100.0)

        # Status label
        if item.status == Status.FAILED:
            retry_note = " (auto-retry exhausted)" if item.max_retries_hit else ""
            self.status_lbl.configure(
                text=f"✗  {item.error or 'Unknown error'}{retry_note}", text_color=ERROR
            )
        elif item.status == Status.RETRYING:
            self.status_lbl.configure(
                text=f"↻  {item.eta or 'Retrying…'}", text_color=WARNING
            )
        elif item.status == Status.COMPLETED:
            size_str = f" · {item.file_size_kb/1024:.1f} MB" if item.file_size_kb > 0 else ""
            self.status_lbl.configure(
                text=f"✓  Completed{size_str}", text_color=SUCCESS
            )
        elif item.status == Status.PROCESSING:
            self.status_lbl.configure(text="⚙  Converting audio…", text_color=WARNING)
        elif item.status == Status.DOWNLOADING:
            pct  = f"{item.progress:.1f}%"
            self.status_lbl.configure(text=f"↓  {pct}", text_color=ACCENT)
        elif item.status == Status.QUEUED:
            self.status_lbl.configure(text="● Queued", text_color=TEXT3)
        elif item.status == Status.CANCELLED:
            self.status_lbl.configure(text="— Cancelled", text_color=TEXT3)

        # Detail (speed + ETA) or playlist info
        if item.is_playlist and item.playlist_count > 0:
            self.detail_lbl.configure(
                text=f"Track {item.playlist_current}/{item.playlist_count}"
            )
        elif item.speed:
            eta = f"  ETA {item.eta}" if item.eta and item.eta != "Unknown" else ""
            self.detail_lbl.configure(text=f"{item.speed}{eta}", text_color=TEXT3)
        else:
            self.detail_lbl.configure(text="")

        # Progress bar colour
        prog_color = ACCENT
        if item.status == Status.COMPLETED:
            prog_color = SUCCESS
        elif item.status == Status.FAILED:
            prog_color = ERROR
        elif item.status == Status.PROCESSING:
            prog_color = WARNING
        self.progress.configure(progress_color=prog_color)

        # Action button — switch to folder icon when done
        if item.status == Status.COMPLETED and self._last_status != Status.COMPLETED:
            self.action_btn.configure(
                text="📂", text_color=ACCENT,
                command=lambda: self._on_open(item.output_path or item.url)
            )
            self.icon_lbl.configure(text_color=SUCCESS)
        elif item.status == Status.FAILED:
            self.action_btn.configure(text="✕", text_color=ERROR)
            self.icon_lbl.configure(text_color=ERROR)
        elif item.status == Status.CANCELLED:
            self.icon_lbl.configure(text_color=TEXT3)

        # Retry button — visible for any failed or cancelled item
        show_retry = (
            self._on_retry is not None
            and item.status in (Status.FAILED, Status.CANCELLED)
        )
        if show_retry:
            self.retry_btn.grid(row=0, column=2, padx=(6, 0))
        else:
            self.retry_btn.grid_remove()

        self._last_status = item.status

    @staticmethod
    def _truncate(text: str, max_len: int) -> str:
        return text if len(text) <= max_len else text[:max_len - 1] + "…"


# ─── Main App Window ─────────────────────────────────────────────────────────
class AudioGrabApp(ctk.CTk):
    def __init__(self, manager: DownloadManager, config, tray, port: int):
        super().__init__()

        self._manager = manager
        self._config  = config
        self._tray    = tray
        self._port    = port
        self._cards: dict[str, DownloadCard] = {}
        self._ui_queue: list = []
        self._ui_lock  = threading.Lock()

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        self._setup_window()
        self._build_ui()

        # Hook download manager updates
        self._manager.on_update = self._schedule_ui_update

        # Periodic refresh
        self.after(200, self._process_ui_updates)

    # ── Window setup ──────────────────────────────────────────────────────────
    def _setup_window(self):
        self.title("AudioGrab")
        self.geometry("700x580")
        self.minsize(600, 480)
        self.configure(fg_color=BG)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Center window
        self.update_idletasks()
        w = self.winfo_reqwidth()
        h = self.winfo_reqheight()
        x = (self.winfo_screenwidth()  - 700) // 2
        y = (self.winfo_screenheight() - 580) // 2
        self.geometry(f"700x580+{x}+{y}")

    # ── Build UI ──────────────────────────────────────────────────────────────
    def _build_ui(self):
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # ── Header ────────────────────────────────────────────────────────────
        header = ctk.CTkFrame(self, fg_color=BG2, corner_radius=0, height=64)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(1, weight=1)
        header.grid_propagate(False)

        logo = ctk.CTkLabel(
            header, text="♬  AudioGrab",
            font=ctk.CTkFont(family="Segoe UI", size=17, weight="bold"),
            text_color=ACCENT
        )
        logo.grid(row=0, column=0, padx=18, pady=16)

        self._url_entry = ctk.CTkEntry(
            header,
            placeholder_text="Paste YouTube / SoundCloud / any URL…",
            font=ctk.CTkFont(size=12),
            height=36,
            fg_color=BG3,
            border_color=BORDER,
            text_color=TEXT1,
            placeholder_text_color=TEXT3,
            corner_radius=8,
        )
        self._url_entry.grid(row=0, column=1, padx=(0, 10), pady=14, sticky="ew")
        self._url_entry.bind("<Return>", lambda e: self._add_url())
        self._url_entry.bind("<Control-v>", lambda e: self.after(50, self._add_if_url))

        self._add_btn = ctk.CTkButton(
            header, text="↓ Download",
            font=ctk.CTkFont(size=12, weight="bold"),
            height=36, width=110,
            fg_color=ACCENT, hover_color=ACCENT2,
            text_color="#000000",
            corner_radius=8,
            command=self._add_url,
        )
        self._add_btn.grid(row=0, column=2, padx=(0, 18), pady=14)

        # ── Tabs ──────────────────────────────────────────────────────────────
        self._tabs = ctk.CTkTabview(
            self,
            fg_color=BG,
            segmented_button_fg_color=BG2,
            segmented_button_selected_color=ACCENT,
            segmented_button_selected_hover_color=ACCENT2,
            segmented_button_unselected_color=BG2,
            segmented_button_unselected_hover_color=BG3,
            text_color=TEXT1,
            text_color_disabled=TEXT3,
            border_width=0,
        )
        self._tabs.grid(row=1, column=0, sticky="nsew", padx=0, pady=0)
        self._tabs.add("  Downloads  ")
        self._tabs.add("  History  ")
        self._tabs.add("  Settings  ")

        self._build_downloads_tab()
        self._build_history_tab()
        self._build_settings_tab()

        # ── Status bar ────────────────────────────────────────────────────────
        statusbar = ctk.CTkFrame(self, fg_color=BG2, corner_radius=0, height=28)
        statusbar.grid(row=2, column=0, sticky="ew")
        statusbar.grid_columnconfigure(1, weight=1)
        statusbar.grid_propagate(False)

        self._srv_lbl = ctk.CTkLabel(
            statusbar,
            text=f"●  Server :{ self._port}",
            font=ctk.CTkFont(size=10),
            text_color=SUCCESS,
        )
        self._srv_lbl.grid(row=0, column=0, padx=14, pady=4)

        self._stat_lbl = ctk.CTkLabel(
            statusbar, text="",
            font=ctk.CTkFont(size=10),
            text_color=TEXT3,
        )
        self._stat_lbl.grid(row=0, column=2, padx=14, pady=4)

    def _build_downloads_tab(self):
        tab = self._tabs.tab("  Downloads  ")
        tab.grid_rowconfigure(1, weight=1)
        tab.grid_columnconfigure(0, weight=1)
        tab.configure(fg_color=BG)

        # toolbar
        toolbar = ctk.CTkFrame(tab, fg_color="transparent")
        toolbar.grid(row=0, column=0, sticky="ew", padx=14, pady=(8, 0))
        toolbar.grid_columnconfigure(0, weight=1)

        self._dl_count_lbl = ctk.CTkLabel(
            toolbar, text="No downloads yet",
            font=ctk.CTkFont(size=11), text_color=TEXT3, anchor="w"
        )
        self._dl_count_lbl.grid(row=0, column=0, sticky="w")

        clear_btn = ctk.CTkButton(
            toolbar, text="Clear finished",
            font=ctk.CTkFont(size=11),
            width=110, height=26,
            fg_color=BG3, hover_color=BORDER,
            text_color=TEXT2, corner_radius=6,
            command=self._clear_finished,
        )
        clear_btn.grid(row=0, column=1)

        # scroll area
        self._dl_scroll = ctk.CTkScrollableFrame(
            tab, fg_color=BG, corner_radius=0,
            scrollbar_button_color=BG3,
            scrollbar_button_hover_color=BORDER,
        )
        self._dl_scroll.grid(row=1, column=0, sticky="nsew", padx=8, pady=8)
        self._dl_scroll.grid_columnconfigure(0, weight=1)

        # empty state
        self._empty_lbl = ctk.CTkLabel(
            self._dl_scroll,
            text="♪\n\nPaste a URL above or use\nthe Chrome extension",
            font=ctk.CTkFont(size=13),
            text_color=TEXT3, justify="center"
        )
        self._empty_lbl.grid(row=0, column=0, pady=80)

    def _build_history_tab(self):
        tab = self._tabs.tab("  History  ")
        tab.grid_rowconfigure(0, weight=1)
        tab.grid_columnconfigure(0, weight=1)
        tab.configure(fg_color=BG)

        self._hist_scroll = ctk.CTkScrollableFrame(
            tab, fg_color=BG, corner_radius=0,
            scrollbar_button_color=BG3,
            scrollbar_button_hover_color=BORDER,
        )
        self._hist_scroll.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        self._hist_scroll.grid_columnconfigure(0, weight=1)

        self._hist_empty = ctk.CTkLabel(
            self._hist_scroll,
            text="No history yet",
            font=ctk.CTkFont(size=13),
            text_color=TEXT3,
        )
        self._hist_empty.grid(row=0, column=0, pady=80)
        self._hist_cards: dict[str, DownloadCard] = {}

    def _build_settings_tab(self):
        tab = self._tabs.tab("  Settings  ")
        tab.grid_columnconfigure(1, weight=1)
        tab.configure(fg_color=BG)

        def row_label(r, text):
            ctk.CTkLabel(
                tab, text=text,
                font=ctk.CTkFont(size=12), text_color=TEXT2, anchor="w"
            ).grid(row=r, column=0, sticky="w", padx=(18, 12), pady=10)

        # Output directory
        row_label(0, "Output Folder")
        dir_frame = ctk.CTkFrame(tab, fg_color="transparent")
        dir_frame.grid(row=0, column=1, sticky="ew", padx=(0, 18), pady=10)
        dir_frame.grid_columnconfigure(0, weight=1)

        self._dir_var = tk.StringVar(value=self._config.output_dir)
        dir_entry = ctk.CTkEntry(
            dir_frame, textvariable=self._dir_var,
            font=ctk.CTkFont(size=11),
            height=32, fg_color=BG3, border_color=BORDER, text_color=TEXT1,
        )
        dir_entry.grid(row=0, column=0, sticky="ew")

        ctk.CTkButton(
            dir_frame, text="Browse", width=70, height=32,
            font=ctk.CTkFont(size=11),
            fg_color=BG3, hover_color=BORDER, text_color=TEXT2,
            corner_radius=6, command=self._browse_dir,
        ).grid(row=0, column=1, padx=(6, 0))

        # Concurrent downloads
        row_label(1, "Parallel Downloads")
        self._concur_var = tk.StringVar(value=str(self._config.concurrent_downloads))
        ctk.CTkSegmentedButton(
            tab,
            values=["1", "2", "3"],
            variable=self._concur_var,
            fg_color=BG3,
            selected_color=ACCENT,
            selected_hover_color=ACCENT2,
            unselected_color=BG3,
            unselected_hover_color=BORDER,
            text_color=TEXT1,
            font=ctk.CTkFont(size=12),
            command=self._save_concur,
        ).grid(row=1, column=1, sticky="w", padx=(0, 18), pady=10)

        # Notifications
        row_label(2, "Notifications")
        self._notif_var = tk.BooleanVar(value=self._config.show_notifications)
        ctk.CTkSwitch(
            tab, text="", variable=self._notif_var,
            progress_color=ACCENT, button_color=TEXT1,
            command=self._save_notif,
        ).grid(row=2, column=1, sticky="w", padx=(0, 18), pady=10)

        # Start minimized
        row_label(3, "Start Minimized")
        self._minimized_var = tk.BooleanVar(value=self._config.start_minimized)
        ctk.CTkSwitch(
            tab, text="", variable=self._minimized_var,
            progress_color=ACCENT, button_color=TEXT1,
            command=self._save_minimized,
        ).grid(row=3, column=1, sticky="w", padx=(0, 18), pady=10)

        # Open output folder
        row_label(4, "")
        ctk.CTkButton(
            tab, text="📂  Open Output Folder",
            font=ctk.CTkFont(size=12),
            height=34, fg_color=BG3, hover_color=BORDER,
            text_color=TEXT2, corner_radius=8,
            command=lambda: self._open_folder(self._config.output_dir),
        ).grid(row=4, column=1, sticky="w", padx=(0, 18), pady=10)

        # Server info
        row_label(5, "Local Server")
        ctk.CTkLabel(
            tab, text=f"http://127.0.0.1:{self._port}",
            font=ctk.CTkFont(size=11), text_color=ACCENT, anchor="w"
        ).grid(row=5, column=1, sticky="w", padx=(0, 18), pady=10)

    # ── Actions ───────────────────────────────────────────────────────────────
    def _add_url(self):
        url = self._url_entry.get().strip()
        if not url:
            return
        self._url_entry.delete(0, "end")
        self._manager.add(url)
        self._tabs.set("  Downloads  ")

    def _add_if_url(self):
        """Auto-add if clipboard content looks like a URL."""
        text = self._url_entry.get().strip()
        if text.startswith(("http://", "https://")):
            self._add_url()

    def _clear_finished(self):
        self._manager.clear_finished()

    def _cancel_item(self, item_id: str):
        self._manager.cancel(item_id)

    def _retry_item(self, item_id: str):
        self._manager.retry(item_id)

    def _open_folder(self, path: str):
        p = Path(path)
        if p.is_file():
            p = p.parent
        elif not p.is_dir():
            p = Path(self._config.output_dir)
        try:
            import os, platform
            if platform.system() == "Windows":
                os.startfile(str(p))
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", str(p)])
            else:
                subprocess.Popen(["xdg-open", str(p)])
        except Exception:
            pass

    def _browse_dir(self):
        path = filedialog.askdirectory(initialdir=self._config.output_dir)
        if path:
            self._dir_var.set(path)
            self._config.set("output_dir", path)

    def _save_concur(self, _=None):
        val = int(self._concur_var.get())
        self._config.set("concurrent_downloads", val)

    def _save_notif(self):
        self._config.set("show_notifications", self._notif_var.get())

    def _save_minimized(self):
        self._config.set("start_minimized", self._minimized_var.get())

    # ── UI update pipeline ────────────────────────────────────────────────────
    def _schedule_ui_update(self):
        """Called from download threads — schedules update on main thread."""
        self.after(0, self._refresh_ui)

    def _process_ui_updates(self):
        self._refresh_ui()
        self.after(250, self._process_ui_updates)

    def _refresh_ui(self):
        try:
            self._refresh_downloads()
            self._refresh_history()
            self._refresh_statusbar()
        except Exception:
            pass

    def _refresh_downloads(self):
        all_items = list(self._manager.items.values())
        active    = [i for i in all_items if i.status not in (
            Status.COMPLETED, Status.FAILED, Status.CANCELLED)]
        finished  = [i for i in all_items if i.status in (
            Status.COMPLETED, Status.FAILED, Status.CANCELLED)]

        # Hide/show empty label
        if all_items:
            self._empty_lbl.grid_remove()
        else:
            self._empty_lbl.grid()

        # Update or create cards
        seen = set()
        for idx, item in enumerate(all_items):
            seen.add(item.id)
            if item.id in self._cards:
                prev_status = self._cards[item.id]._last_status
                self._cards[item.id].update_card(item)
                # Fire notification on COMPLETED transition (not on card creation)
                if (prev_status != Status.COMPLETED
                        and item.status == Status.COMPLETED
                        and self._config.show_notifications):
                    self._tray.notify("Download Complete", f"✓ {item.title}")
            else:
                card = DownloadCard(
                    self._dl_scroll, item,
                    on_cancel=self._cancel_item,
                    on_open_folder=self._open_folder,
                    on_retry=self._retry_item,
                )
                card.grid(row=idx, column=0, sticky="ew", pady=(0, 6), padx=2)
                self._cards[item.id] = card

        # Remove stale cards
        for iid in list(self._cards.keys()):
            if iid not in seen:
                self._cards[iid].destroy()
                del self._cards[iid]

        # Re-grid all in order
        for idx, item in enumerate(all_items):
            if item.id in self._cards:
                self._cards[item.id].grid(row=idx, column=0, sticky="ew", pady=(0, 6), padx=2)

        # Count label
        n_active   = len(active)
        n_finished = len(finished)
        n_hist     = len(self._manager._history)
        parts = []
        if n_active:    parts.append(f"{n_active} active")
        if n_finished:  parts.append(f"{n_finished} finished")
        if n_hist:      parts.append(f"{n_hist} in history")
        self._dl_count_lbl.configure(text="  ·  ".join(parts) if parts else "No downloads yet")

        # Tray title
        if n_active:
            self._tray.update_title(f"AudioGrab — {n_active} downloading")
        else:
            self._tray.update_title("AudioGrab")

    def _refresh_history(self):
        history = self._manager.get_finished_items()
        if not history:
            self._hist_empty.grid()
            return
        self._hist_empty.grid_remove()
        seen = set()
        for idx, item in enumerate(reversed(history)):  # newest first
            seen.add(item.id)
            if item.id not in self._hist_cards:
                card = DownloadCard(
                    self._hist_scroll, item,
                    on_cancel=lambda _: None,  # no cancel in history
                    on_open_folder=self._open_folder,
                    on_retry=self._retry_item,
                )
                card.grid(row=idx, column=0, sticky="ew", pady=(0, 6), padx=2)
                self._hist_cards[item.id] = card
            else:
                self._hist_cards[item.id].grid(row=idx, column=0, sticky="ew", pady=(0, 6), padx=2)
        # Remove cards no longer in history
        for iid in list(self._hist_cards.keys()):
            if iid not in seen:
                self._hist_cards[iid].destroy()
                del self._hist_cards[iid]

    def _refresh_statusbar(self):
        sd = self._manager.status_dict()
        parts = []
        if sd["active"]:  parts.append(f"{sd['active']} downloading")
        if sd["queued"]:  parts.append(f"{sd['queued']} queued")
        if sd["completed"]: parts.append(f"{sd['completed']} done")
        self._stat_lbl.configure(text="  ·  ".join(parts))

    # ── Window lifecycle ──────────────────────────────────────────────────────
    def _on_close(self):
        """Minimize to tray instead of quitting."""
        self.withdraw()

    def show_window(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    def hard_quit(self):
        self._manager.stop()
        try:
            self.destroy()
        except Exception:
            pass
        import os; os._exit(0)
