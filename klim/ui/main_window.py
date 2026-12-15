from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

import psutil
from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMainWindow, QMessageBox, QSystemTrayIcon

from ..assistant.observer import Observer
from ..core.feed import Feed
from ..core.hub import Hub
from ..sources.capture import Kind, SourceSpec, Status
from ..sources.discovery import CameraInfo, discover_cameras
from .imagelab import ImageLab, ImageView
from .memory_panel import MemoryPanel
from .overlay import LAYER_HELP, Layers
from .viewport import FeedGrid, FeedView

WEB = Path(__file__).parent / "web"


class Bridge(QObject):
    actionReceived = Signal(dict)
    commandReceived = Signal(str)
    holeChanged = Signal(int, int, int, int)
    pageReady = Signal()
    bootFinished = Signal()

    @Slot(str)
    def action(self, payload: str):
        try:
            self.actionReceived.emit(json.loads(payload))
        except json.JSONDecodeError:
            pass

    @Slot(str)
    def command(self, text: str):
        self.commandReceived.emit(text)

    @Slot(int, int, int, int)
    def hole(self, x, y, w, h):
        self.holeChanged.emit(x, y, w, h)

    @Slot()
    def ready(self):
        self.pageReady.emit()

    @Slot()
    def booted(self):
        self.bootFinished.emit()


class Page(QWebEnginePage):
    def javaScriptConsoleMessage(self, level, message, line, source):
        if os.environ.get("KLIM_JS_DEBUG") or level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            print(f"[js:{line}] {message}", flush=True)


class Signals(QObject):
    boot = Signal(str, str, float)
    reply = Signal(str, str)
    status = Signal(str)
    error = Signal(str)
    cameras = Signal(list)
    labChanged = Signal()
    migrated = Signal(str)
    cloudDone = Signal(dict)


class MainWindow(QMainWindow):
    def __init__(self, args):
        super().__init__()
        self.args = args
        self.demo = bool(getattr(args, "demo", False))
        self.setWindowTitle("KLIM" + (" · DEMO" if self.demo else ""))
        self.resize(1680, 980)
        self.setWindowFlag(Qt.FramelessWindowHint, True)
        QShortcut(QKeySequence("F11"), self, self.toggle_fullscreen)
        QShortcut(QKeySequence("Ctrl+Q"), self, self.close)
        self._said: dict = {}
        self._last_say = 0.0
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(QApplication.windowIcon() or QIcon(), self)
            self.tray.setToolTip("Klim")
            self.tray.show()
        self.feed_full = False
        QShortcut(QKeySequence("Esc"), self, self.exit_feed_full)
        self.hub = Hub()
        try:
            from ..memory.store import MemoryStore
            self.hub.memory = MemoryStore()
        except Exception as e:
            print("face memory unavailable:", e, flush=True)
        self.memory_panel = MemoryPanel(self.hub.memory)
        self.attendance = None
        if self.hub.memory is not None:
            try:
                from ..attendance import Attendance
                self.attendance = Attendance(self.hub.memory)
            except Exception as e:
                print("attendance unavailable:", e, flush=True)
        self.hub.attendance = self.attendance
        if self.demo and self.hub.memory is not None and self.attendance is not None:
            try:
                from ..demo import seed
                added = seed(self.hub.memory, self.attendance)
                from ..config import data_dir
                print(f"[DEMO] sample roster: {added} added · data in {data_dir()}", flush=True)
            except Exception as e:
                print(f"[DEMO] roster seed failed: {e}", flush=True)
        self.cloud = None
        if self.hub.memory is not None:
            try:
                from ..cloud import CloudBackup
                self.cloud = CloudBackup(self.hub.memory)
            except Exception as e:
                print("cloud backup unavailable:", e, flush=True)
        self.lan = None
        self._clouding = False
        self._cloud_manual = False
        self._att_sent = None
        self._modal = False
        self.layers = Layers()
        self.hub.display, self.hub.display_help = self.layers, LAYER_HELP
        self.observer = Observer(self.hub)
        self.sig = Signals()
        self.mode = "attendance" if self.attendance is not None else "live"
        self.selected: int | None = None
        self.cameras: list[CameraInfo] = []
        self.booted = False
        self._page_ready = False
        self._pending_js: list[str] = []
        self._log_buf: list[dict] = []
        self._proc = psutil.Process()
        psutil.cpu_percent(None)

        self.web = QWebEngineView(self)
        self.page = Page(self.web)
        self.web.setPage(self.page)
        s = self.page.settings()
        s.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        s.setAttribute(QWebEngineSettings.ShowScrollBars, False)
        self.page.setBackgroundColor("#f2ebdd")  # ivory, see tokens.css
        self.bridge = Bridge()
        self.channel = QWebChannel(self.page)
        self.channel.registerObject("bridge", self.bridge)
        self.page.setWebChannel(self.channel)
        self.setCentralWidget(self.web)

        self.grid = FeedGrid(self.web)
        self.lab = ImageLab(on_change=self.sig.labChanged.emit, memory=self.hub.memory)
        self.imageview = ImageView(self.lab, self.layers, self.web)
        self.grid.hide()
        self.imageview.hide()
        self._hole = (0, 0, 0, 0)

        b = self.bridge
        b.actionReceived.connect(self.on_action)
        b.commandReceived.connect(self.on_command)
        b.holeChanged.connect(self.on_hole)
        b.pageReady.connect(self.on_page_ready)
        b.bootFinished.connect(self.on_booted)
        self.sig.boot.connect(self.on_boot_step)
        self.sig.reply.connect(self.on_reply)
        self.sig.status.connect(lambda t: self.js(f"G.status({json.dumps(t)})"))
        self.sig.error.connect(self.on_observer_error)
        self.sig.cameras.connect(self.on_cameras)
        self.sig.migrated.connect(self.on_memory_migrated)
        self.sig.labChanged.connect(self.on_lab_changed)
        self.sig.cloudDone.connect(self.on_cloud_done)
        self.imageview.faceClicked.connect(lambda k, sh: (self.lab.set_ab(k) if sh else self.lab.inspect(k)))
        self.observer.on_reply = lambda h, body: self.sig.reply.emit(h, body)
        self.observer.on_status = lambda t: self.sig.status.emit(t)
        self.observer.on_error = lambda m: self.sig.error.emit(m)

        self.render_timer = QTimer(self, interval=16, timeout=self.on_render)
        self.state_timer = QTimer(self, interval=250, timeout=self.push_state)
        self.tick_timer = QTimer(self, interval=200, timeout=self.on_tick)
        self.cloud_timer = None
        if self.cloud is not None and self.cloud.configured:
            from ..cloud import every_minutes
            self.cloud_timer = QTimer(self, interval=int(every_minutes() * 60000), timeout=self.sync_cloud)
            self.cloud_timer.start()
            QTimer.singleShot(9000, self.sync_cloud)

        self.web.load(QUrl.fromLocalFile(str(WEB / "index.html")))

    def js(self, code: str):
        if not self._page_ready:
            self._pending_js.append(code)
        else:
            self.page.runJavaScript(code)

    def log(self, k: str, text: str = "", cls: str = ""):
        self._log_buf.append({"t": time.strftime("%H:%M:%S"), "k": k, "text": text, "cls": cls})
        # The windowed build has no console, so __main__ points stdout at klim.log: this is
        # what makes a line like the PHONE address readable from outside the app.
        print(f"[{k}] {text}".rstrip(), flush=True)

    def on_page_ready(self):
        self._page_ready = True
        self.memory_panel.page_reloaded()
        for c in self._pending_js:
            self.page.runJavaScript(c)
        self._pending_js.clear()
        if self.args.skip_boot:
            self.js("$('#boot').hide()")
            threading.Thread(target=self._boot_worker, args=(True,), daemon=True).start()
        else:
            self.js("G.bootStart()")
            threading.Thread(target=self._boot_worker, daemon=True).start()

    def on_hole(self, x, y, w, h):
        self._hole = (x, y, w, h)
        self._place_views()

    def _place_views(self):
        x, y, w, h = self._hole
        for wdg in (self.grid, self.imageview):
            if wdg is self.grid and self.feed_full:
                wdg.setGeometry(0, 0, self.web.width(), self.web.height())
            else:
                wdg.setGeometry(x, y, w, h)
            wdg.raise_()
        self._sync_views()

    def _sync_views(self):
        """The feed widgets are native windows above the page: hide them under dialogs and
        when the attendance console has nothing to show."""
        modal = getattr(self, "_modal", False)
        live = self.mode in ("live", "attendance") and not modal
        if self.mode == "attendance" and not self.hub.feeds:
            live = False
        self.grid.setVisible(live)
        self.imageview.setVisible(self.mode == "images" and not modal)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "feed_full", False):
            self._place_views()

    def cycle_expand(self, fid: int):
        if self.grid.expanded != fid:
            self.grid.expanded, self.feed_full = None, False
            self.grid.toggle_expand(fid)
        elif not self.feed_full:
            self.set_feed_full(fid, True)
            return
        else:
            self.set_feed_full(fid, False)
            self.grid.toggle_expand(fid)
        self._place_views()

    def set_feed_full(self, fid: int | None, on: bool):
        self.feed_full = bool(on and fid is not None)
        if self.feed_full:
            self.grid.expanded = fid
            self.grid.setFocus()
        self._place_views()
        self.grid._layout()

    def exit_feed_full(self):
        if self.feed_full:
            self.set_feed_full(None, False)

    def _boot_worker(self, quiet=False):
        emit = self.sig.boot.emit
        steps = []
        t0 = time.time()
        emit("line", "x0.0/klim", 0)
        emit("load", "resources.runtime.onnx", 5)
        from ..inference.runtime import shared_session
        from ..config import YUNET_MODEL
        from ..inference.models import make_detector, make_embedder
        s1 = shared_session(YUNET_MODEL)
        emit("line", f"+0.1/{'dml' if s1.on_gpu else 'cpu'}  {s1.provider}", 0)
        emit("load", "resources.models.klimfaces", 20)
        import numpy as np
        s1.run(np.zeros((1, 3, 640, 640), np.float32))
        emit("load", "resources.models.face_landmarker", 35)
        from ..inference.landmarks import FaceLandmarks
        FaceLandmarks().close()
        emit("line", "[mesh] 478pt + iris + blendshapes", 0)
        emit("load", "resources.models.detector", 45)
        det = make_detector()
        det.detect(np.zeros((480, 640, 3), np.uint8))
        emit("line", f"[det] {det.profile.display}", 0)
        emit("load", "resources.models.recognition", 55)
        emb = make_embedder()
        emb.embed(np.zeros((112, 112, 3), np.uint8), np.array([[38, 52], [74, 52], [56, 72], [42, 92], [70, 92]], np.float32))
        emit("line", f"[rec] {emb.profile.display}", 0)
        mem = self.hub.memory
        if mem is not None and mem.stray_removed:
            emit("line", f"[mem] removed {mem.stray_removed} stored view(s) that showed someone else", 0)
        if mem is not None and mem.reset_reason:
            emit("line", f"[mem] reset: {mem.reset_reason}", 0)
        if mem is not None and (mem.migrate_from or mem.needs_audit):
            emit("line", f"[mem] {'upgrading face memory to ' + emb.profile.display if mem.migrate_from else 'auditing stored views'}"
                         " (background)", 0)
            threading.Thread(target=self._migrate_memory, args=(mem, emb, det), daemon=True,
                             name="memory-migration").start()
        emit("load", "linking.video.feeds", 62)
        cams = discover_cameras(probe=True)
        for c in cams:
            steps.append(c)
            emit("line", f"feed_{c.index} [{'x' if c.available else ' '}] {c.name}", 0)
        self.sig.cameras.emit(cams)
        emit("load", "linking.observer", 85)
        prov = self.observer.provider
        emit("line", f"[observer] {prov + ': ' + self.observer.model_name if prov != 'none' else 'offline: no key'}", 0)
        emit("load", "system.online", 100)
        while time.time() - t0 < (0.5 if quiet else 2.5):
            time.sleep(0.1)
        emit("done", "", 100)

    def _migrate_memory(self, mem, emb, det):
        from ..inference.models import display_name
        """Re-make stored descriptors for a new recognition model from the photos memory keeps (worker thread;
        recognition stays paused meanwhile, tracking runs)."""
        try:
            if mem.migrate_from:
                r = mem.migrate(emb, det)
                self.sig.migrated.emit(f"face memory upgraded: {r['profiles']} profiles, {r['views']} views re-made "
                                       f"from stored photos in {r['seconds']:.0f}s, {r['dropped']} unusable dropped "
                                       f"({display_name(r['from'])} -> {display_name(r['to'])})")
            else:
                r = mem.audit_views(emb, det)
                self.sig.migrated.emit(f"face memory audited: {r['dropped']} of {r['views']} stored views were barely "
                                       f"recognisable and removed ({r['seconds']:.0f}s)")
        except Exception as e:
            import traceback
            traceback.print_exc()
            mem.migration_progress = None
            self.sig.migrated.emit(f"FAILED: face memory upgrade: {e!r}; recognition paused, restart to retry")

    def on_memory_migrated(self, msg: str):
        failed = msg.startswith("FAILED")
        self.log("MEMORY", msg, "alert" if failed else "")
        self.js(f"G.say({json.dumps('MEMORY UPGRADE FAILED' if failed else 'MEMORY UPGRADED')})")
        self.push_state()

    def on_boot_step(self, kind, text, pct):
        if kind == "line":
            self.js(f"G.bootLine({json.dumps(text)})")
            self.log("BOOT", text)
        elif kind == "load":
            self.js(f"G.bootLoad({json.dumps(text)}, {pct})")
        elif kind == "done":
            if self.args.skip_boot:
                self.on_booted()
            else:
                self.js("G.bootDone()")

    def on_booted(self):
        if self.booted:
            return
        self.booted = True
        if self.demo:
            self.log("DEMO", "DEMO MODE - sample roster, separate book, approved footage only")
            self.js("G.say('DEMO MODE - SAMPLE DATA')")
            self.js("setTimeout(function(){ if (G.attNotice) G.attNotice('DEMO MODE - sample roster and a separate book', false); }, 800)")
        self.set_mode(self.mode)
        self.render_timer.start()
        self.state_timer.start()
        self.tick_timer.start()
        self.start_lan()
        if self.args.skip_boot:
            self.js("G.say('WHAT ARE YOUR COMMANDS ?')")
        for spec in self.args.initial_sources:
            if spec.kind == Kind.CAMERA:
                cam = next((c for c in self.cameras if c.index == int(spec.ref)), None)
                if cam:
                    spec.camera, spec.name = cam, cam.name
            self.open_feed(spec)
        if self.args.images:
            self.lab.add_paths(self.args.images)
            self.set_mode("images")
        self._first_camera_is_entry()

    def on_cameras(self, cams):
        self.cameras = cams

    def open_feed(self, spec: SourceSpec) -> Feed:
        feed = Feed(spec)
        self.hub.add_feed(feed)
        feed.start()
        v = FeedView(feed, self.layers, self.hub)
        v.selected.connect(self.select_feed)
        v.subjectClicked.connect(lambda fid, sid: self.focus(fid, sid))
        v.menuAction.connect(self.on_feed_menu)
        self.grid.add(v)
        v.expandToggled.disconnect()
        v.expandToggled.connect(self.cycle_expand)
        self.select_feed(feed.id)
        self.log("LINK", f"{feed.name} ← {spec.label}")
        if self.mode == "live":
            self.grid.raise_()
        self._sync_views()
        return feed

    def close_feed(self, fid: int):
        f = self.hub.feeds.get(fid)
        if not f:
            return
        if self.grid.expanded == fid:
            self.set_feed_full(None, False)
        self.grid.remove(fid)
        threading.Thread(target=self.hub.remove_feed, args=(fid,), daemon=True).start()
        if self.hub.focus and self.hub.focus[0] == fid:
            self.hub.focus = None
        self.log("UNLINK", f.name)
        if self.selected == fid:
            self.selected = next(iter(k for k in self.hub.feeds if k != fid), None)
            self.grid.set_selected(self.selected)
        self._sync_views()

    def select_feed(self, fid):
        self.selected = fid
        self.grid.set_selected(fid)

    def focus(self, fid, sid):
        if sid is None or (self.hub.focus == (fid, sid)):
            self.hub.focus = None
        else:
            self.hub.focus = (fid, sid)
            self.select_feed(fid)

    def on_feed_menu(self, fid, key):
        f = self.hub.feeds.get(fid)
        if not f:
            return
        if key.startswith("focus:"):
            self.focus(fid, int(key.split(":")[1]))
        elif key.startswith("suppress:"):
            sid = int(key.split(":")[1])
            f.suppress_subject(sid)
            self.log("EXCLUDE", f"{f.name}/S{sid:02d}")
        else:
            self.on_action({"name": key, "args": {"feed": str(fid)}})

    def on_action(self, msg: dict):
        name, a = msg.get("name"), msg.get("args", {})
        fid = int(a["feed"]) if a.get("feed", "").isdigit() else self.selected
        f = self.hub.feeds.get(fid) if fid is not None else None
        if name == "mode":
            self.set_mode(a.get("mode", "live"))
        elif name == "select" and f:
            self.select_feed(fid)
        elif name == "open_camera":
            idx = int(a["index"])
            cam = next((c for c in self.cameras if c.index == idx), None)
            self.open_feed(SourceSpec(Kind.CAMERA, str(idx), cam.name if cam else f"Camera {idx}", camera=cam))
        elif name == "rescan":
            busy = {int(f.spec.ref) for f in self.hub.feeds.values() if f.spec.kind == Kind.CAMERA}
            threading.Thread(target=lambda: self.sig.cameras.emit(discover_cameras(True, skip=busy)), daemon=True).start()
            self.log("SCAN", "enumerating video devices")
        elif name == "add_stream":
            url, ok = QInputDialog.getText(self, "NETWORK FEED", "RTSP / HTTP / UDP URL:")
            if ok and url.strip():
                self.open_feed(SourceSpec(Kind.STREAM, url.strip(), _short_url(url.strip())))
        elif name == "add_file":
            paths, _ = QFileDialog.getOpenFileNames(self, "VIDEO FILES", "", "Video (*.mp4 *.avi *.mkv *.mov *.wmv *.webm *.m4v);;All (*)")
            for p in paths:
                self.open_feed(SourceSpec(Kind.FILE, p))
        elif name == "tracking" and f:
            (f.stop_tracking if f.tracking else f.start_tracking)()
        elif name == "pause" and f:
            f.capture.set_paused(not f.capture.paused)
        elif name == "small" and f:
            f.settings.small_faces = not f.settings.small_faces
        elif name == "landmarks" and f:
            f.settings.landmarks = not f.settings.landmarks
        elif name == "expand" and f:
            self.set_feed_full(None, False)
            self.grid.toggle_expand(fid)
        elif name == "fullscreen" and f:
            self.set_feed_full(fid, not (self.feed_full and self.grid.expanded == fid))
        elif name == "close" and f:
            self.close_feed(fid)
        elif name == "focus":
            sid = a.get("subject")
            self.focus(fid, int(sid) if sid and sid.isdigit() else None)
        elif name == "suppress" and f and a.get("subject", "").isdigit():
            f.suppress_subject(int(a["subject"]))
            self.hub.focus = None
        elif name == "layer":
            self.layers.toggle(a.get("layer", ""))
            if a.get("layer") in Hub.MESH_LAYERS and getattr(self.layers, a.get("layer"), False):
                for x in self.hub.feeds.values():
                    x.settings.landmarks = True
        elif name == "style":
            self.layers.style = a.get("style", "hud")
        elif name == "open_images":
            paths, _ = QFileDialog.getOpenFileNames(self, "PHOTOGRAPHS", "", "Images (*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp)")
            if paths:
                self.lab.add_paths(paths)
        elif name == "open_folder":
            d = QFileDialog.getExistingDirectory(self, "IMAGE COLLECTION")
            if d:
                self.lab.add_paths([d])
        elif name == "clear_images":
            self.lab.clear()
        elif name == "select_image":
            self.lab.current = int(a.get("index", 0))
            self.lab.inspected = None
            self.on_lab_changed()
        elif name == "inspect":
            self.lab.inspect(a.get("key", ""))
        elif name == "set_ab":
            self.lab.set_ab(a.get("key", ""))
        elif name == "snapshot" and f:
            path = self.snapshot(fid)
            if path:
                self.js("G.say('SNAPSHOT SAVED')")
        elif name == "clear_compare":
            self.lab.ab.clear()
            self.on_lab_changed()
        elif name == "phone":
            self.show_lan()
        elif name == "cloud_backup":
            self.sync_cloud(True)
        elif name.startswith("att_"):
            self._attendance_action(name, a)
        elif name.startswith("mem_") or name == "remember":
            self._memory_action(name, a)
        self.push_state()

    def _memory_action(self, name: str, a: dict):
        mem = self.hub.memory
        if mem is None:
            return
        pid = int(a["person"]) if str(a.get("person", "")).isdigit() else self.memory_panel.selected
        if name == "mem_select":
            self.memory_panel.selected = pid
        elif name in ("mem_open", "mem_page"):
            if pid is not None and mem.person(pid) is not None:
                self.memory_panel.selected = self.memory_panel.page = pid
                if self.mode != "memory":
                    self.set_mode("memory")
        elif name == "mem_back":
            self.memory_panel.page = None
        elif name == "mem_notes" and pid is not None:
            p = mem.person(pid)
            text, ok = QInputDialog.getMultiLineText(self, "OPERATOR NOTES", f"Notes on {p.name if p else pid}:",
                                                     p.notes if p else "")
            if ok:
                mem.set_notes(pid, text)
                self.log("MEMORY", f"P-{pid:04d} notes updated")
        elif name == "mem_alert" and pid is not None:
            on = pid not in mem.alert_ids()
            mem.set_alert(pid, on)
            self.log("MEMORY", f"P-{pid:04d} " + ("added to the watchlist: alert when seen" if on else
                                                  "removed from the watchlist"))
            self.js(f"G.say({json.dumps('WATCHLIST UPDATED')})")
        elif name == "mem_locate" and pid is not None:
            for f in self.hub.feeds.values():
                r = f.latest()
                t = next((t for t in (r.tracks if r else []) if t.person_id == pid and t.visible), None)
                if t is not None:
                    self.set_mode("live")
                    self.select_feed(f.id)
                    self.focus(f.id, t.id)
                    break
            else:
                self.js("G.say('SUBJECT NOT IN VIEW')")
        elif name in ("cand_confirm", "cand_reject") and str(a.get("cand", "")).isdigit():
            r = mem.resolve_candidate(int(a["cand"]), confirm=name == "cand_confirm")
            self.log("MEMORY", f"possible sighting {r}" + (f" (P-{pid:04d})" if pid is not None else ""))
        elif name == "mem_toggle":
            if mem.migrate_from or mem.needs_audit:
                self.js("G.say('MEMORY UPGRADE IN PROGRESS')")
            else:
                mem.enabled = not mem.enabled
                self.log("MEMORY", "recognition " + ("enabled" if mem.enabled else "paused"))
        elif name == "mem_rename" and pid is not None:
            p = mem.person(pid)
            text, ok = QInputDialog.getText(self, "LABEL PROFILE", f"Label for {p.code if p else pid}:",
                                            text=p.label if p else "")
            if ok:
                mem.rename(pid, text)
                self.log("MEMORY", f"P-{pid:04d} labelled {text!r}")
        elif name == "mem_merge" and pid is not None:
            others = [p for p in mem.persons() if p.id != pid]
            if not others:
                return
            items = [f"{p.code}  {p.label}".strip() for p in others]
            choice, ok = QInputDialog.getItem(self, "MERGE PROFILE",
                                              f"P-{pid:04d} is the same person as:", items, 0, False)
            if ok:
                target = others[items.index(choice)].id
                mem.merge(target, pid)
                self.memory_panel.selected = target
                if self.memory_panel.page is not None:
                    self.memory_panel.page = target
                self.log("MEMORY", f"P-{pid:04d} merged into P-{target:04d}")
        elif name == "mem_merge_into" and pid is not None and str(a.get("target", "")).isdigit():
            target = int(a["target"])
            keep, drop = min(pid, target), max(pid, target)
            if QMessageBox.question(self, "MERGE", f"P-{drop:04d} and P-{keep:04d} are the same person?\n"
                                                    f"P-{drop:04d} will be folded into P-{keep:04d}.") \
                    == QMessageBox.StandardButton.Yes:
                mem.merge(keep, drop)
                self.memory_panel.selected = keep
                if self.memory_panel.page is not None:
                    self.memory_panel.page = keep
                self.log("MEMORY", f"P-{drop:04d} merged into P-{keep:04d}")
        elif name == "mem_forget" and pid is not None:
            if QMessageBox.question(self, "FORGET", f"Permanently delete P-{pid:04d} and its history?") \
                    == QMessageBox.StandardButton.Yes:
                mem.forget(pid)
                self.memory_panel.selected = None
                self.log("MEMORY", f"P-{pid:04d} forgotten")
        elif name == "mem_dismiss" and pid is not None and str(a.get("target", "")).isdigit():
            mem.dismiss_pair(pid, int(a["target"]))
            self.log("MEMORY", f"P-{pid:04d} and P-{int(a['target']):04d} marked as different people")
        elif name == "mem_view_remove" and str(a.get("view", "")).isdigit():
            msg = "Remove this stored view from the profile?\n(Use it when the photo shows someone else.)"
            if QMessageBox.question(self, "REMOVE VIEW", msg) == QMessageBox.StandardButton.Yes:
                ok = mem.remove_view(int(a["view"]))
                self.log("MEMORY", "view removed" if ok else "a profile keeps at least one view")
        elif name == "mem_merge_certain":
            n = sum(1 for *_, sc in mem.duplicate_pairs(threshold=mem.certain_duplicate, limit=10_000))
            msg = (f"{n} profile pair(s) are near-identical (similarity >= {mem.certain_duplicate:.2f}; different "
                   "people never score this high). Fold each into the older profile?\nThis cannot be undone.")
            if n and QMessageBox.question(self, "MERGE CERTAIN DUPLICATES", msg) == QMessageBox.StandardButton.Yes:
                done = mem.merge_certain_duplicates()
                self.log("MEMORY", f"merged {len(done)} certain duplicate profile(s)")
                self.memory_panel.selected = None
        elif name == "mem_review":
            self.memory_panel.review = not self.memory_panel.review
        elif name == "mem_prune":
            ids = mem.prunable(7)
            if not ids:
                self.js("G.say('NOTHING TO PRUNE')")
            elif QMessageBox.question(self, "PRUNE", f"Forget {len(ids)} unlabelled one-off profile(s) "
                                                     "not seen for 7+ days?") == QMessageBox.StandardButton.Yes:
                self.log("MEMORY", f"pruned {mem.prune(7)} one-off profiles")
        elif name == "mem_clear":
            if QMessageBox.question(self, "CLEAR MEMORY", "Permanently delete every profile and all history?") \
                    == QMessageBox.StandardButton.Yes:
                mem.clear()
                self.memory_panel.selected = None
                self.log("MEMORY", "all profiles deleted")
        elif name == "remember":
            r = self.lab.remember(a.get("key", ""))
            if r:
                self.log("MEMORY", r)
                self.js(f"G.say({json.dumps(r.split(' (')[0].upper())})")

    @staticmethod
    def operator_name() -> str:
        """Who is at the console, for the audit trail. KLIM_OPERATOR wins."""
        return (os.environ.get("KLIM_OPERATOR") or os.environ.get("USERNAME") or "operator").strip()[:48]

    def _attendance_action(self, name: str, a: dict):
        if self.attendance is None:
            self.js("G.attNotice('Face memory is unavailable, so attendance cannot run.')")
            return
        try:
            if name == "att_modal":
                self._modal = str(a.get("open", 0)) in ("1", "True", "true")
                self._sync_views()
            elif name == "att_role":
                fid = int(a["feed"])
                if self.hub.feeds.get(fid) is None:
                    raise ValueError("That camera is no longer connected.")
                feed = self.hub.feeds.get(fid)
                role = self.attendance.set_role(fid, a.get("role", "sight"), self.operator_name(),
                                                camera=feed.spec.label if feed is not None else "")
                wording = {"in": "an entry", "out": "an exit", "sight": "a sighting"}[role]
                self.log("ATTENDANCE", f"FEED-{fid:02d} role set to {role.upper()}")
                self.js(f"G.attNotice({json.dumps('FEED-%02d is now %s camera' % (fid, wording))})")
            elif name == "att_enrol":
                emp = self.attendance.enrol(int(a["person"]), a.get("name", ""), a.get("code", ""),
                                            a.get("department", ""))
                self.log("ATTENDANCE", f"{emp['code']} {emp['name']} enrolled")
                self.js(f"G.attNotice({json.dumps('%s enrolled as %s' % (emp['name'], emp['code']))})")
            elif name == "att_remove":
                pid = int(a["person"])
                p = self.hub.memory.person(pid)
                self.attendance.unenrol(pid)
                self.log("ATTENDANCE", f"{p.name if p else pid} removed from the roster")
                self.js(f"G.attNotice({json.dumps('%s removed from the roster' % (p.name if p else 'Employee'))})")
            elif name == "att_report":
                self.attendance.set_report(a.get("month", ""), a.get("person") or None)
                self.push_state()
            elif name == "att_settings":
                st = self.attendance.save_settings(a.get("start"), a.get("end"), a.get("grace"),
                                                   a.get("days"), a.get("auto_out"))
                self.log("ATTENDANCE", f"shift {st['start_text']}-{st['end_text']}, grace {st['grace']}m, "
                                       f"{len(st['days'])} working days")
                self.js(f"G.attNotice({json.dumps('Shift %s-%s saved' % (st['start_text'], st['end_text']))})")
                self.push_state()
            elif name == "att_punch":
                ev = self.attendance.manual_punch(int(a["person"]), a.get("kind", ""),
                                                  a.get("reason", ""), self.operator_name())
                self.log("ATTENDANCE", f"manual {ev['kind']} recorded for {a.get('person')} "
                                       f"by {self.operator_name()}: {a.get('reason')}")
                self.js("G.attNotice('Manual punch recorded')")
                self.push_state()
            elif name == "att_correct":
                ev = self.attendance.correct_event(int(a["event"]), a.get("reason", ""),
                                                   self.operator_name(), a.get("kind") or None)
                self.log("ATTENDANCE", f"punch {a.get('event')} corrected to {ev['kind']} "
                                       f"by {self.operator_name()}: {a.get('reason')}")
                self.js("G.attNotice('Punch corrected')")
                self.push_state()
            elif name == "att_day":
                day = a.get("day", "")
                self.attendance.set_day(int(a["person"]), day, a.get("in", ""),
                                        a.get("out", ""), a.get("note", ""), a.get("leave", ""),
                                        reason=a.get("reason", "") or a.get("note", ""),
                                        operator=self.operator_name())
                if "holiday" in a:
                    if str(a.get("holiday")) in ("1", "True", "true"):
                        self.attendance.set_holiday(day)
                    else:
                        self.attendance.clear_holiday(day)
                self.log("ATTENDANCE", f"day {day} corrected for person {a.get('person')}")
                self.js("G.attNotice('Day saved')")
                self.push_state()
            elif name == "att_day_clear":
                self.attendance.clear_day(int(a["person"]), a.get("day", ""),
                                          reason=a.get("reason", ""), operator=self.operator_name())
                self.log("ATTENDANCE", f"day {a.get('day')} correction cleared")
                self.js("G.attNotice('Correction cleared')")
                self.push_state()
            elif name == "att_export":
                path = self.attendance.export_csv(a.get("month") or time.strftime("%Y-%m"))
                self.log("ATTENDANCE", f"timesheet exported to {path}")
                self.js(f"G.attNotice({json.dumps('Saved ' + path)})")
        except Exception as e:
            msg = str(e) or type(e).__name__
            self.log("ATTENDANCE", msg, "alert")
            self.js(f"G.attNotice({json.dumps(msg)}, true)")

    def _first_camera_is_entry(self):
        """A fresh book with one camera is a door: book people in, don't just watch them.

        The rule itself lives in Attendance.first_run_entry so it can be tested
        without a GUI."""
        if self.attendance is None:
            return
        cameras = sorted((f for f in self.hub.feeds.values() if f.spec.kind == Kind.CAMERA),
                         key=lambda f: f.id)
        if not cameras:
            return
        try:
            fid = self.attendance.first_run_entry([f.id for f in cameras])
            if fid is None:
                return
            first = next((f for f in cameras if f.id == fid), None)
            self.log("ATTENDANCE", f"{first.name if first else 'FEED-%02d' % fid} is the entry camera "
                                    "on this first run")
        except Exception as e:
            self.log("ATTENDANCE", f"could not set the entry camera: {e}", "alert")

    def start_lan(self):
        """Serve the read-only phone tracking page on the office network."""
        if self.lan is not None or self.attendance is None:
            return
        if str(os.environ.get("KLIM_LAN", "1")).strip().lower() in ("0", "off", "no", "false"):
            self.log("PHONE", "phone tracking is off (KLIM_LAN=0)")
            return
        try:
            from ..lanserver import LanServer
            lan = LanServer(self.attendance)
            url = lan.start()
            self.lan = lan
            if url:
                self.log("PHONE", f"tracking at {url.rstrip('/')} · PIN {lan.pin}"
                                  " · the phone warns once about the certificate")
            else:
                self.log("PHONE", lan.error or "phone tracking could not start", "alert")
        except Exception as e:
            self.log("PHONE", f"phone tracking unavailable: {e}", "alert")

    def show_lan(self):
        if self.lan is None or not self.lan.running:
            msg = (self.lan.error if self.lan is not None and self.lan.error else
                   "Phone tracking is off. Set KLIM_LAN=1, restart the console, then tap Phone again.")
            self.log("PHONE", msg, "alert")
            self.js(f"G.attNotice({json.dumps(msg)}, true)")
            return
        url = self.lan.url
        self.log("PHONE", f"open {url.rstrip('/')} on a phone · PIN {self.lan.pin}")
        self.show_lan_qr(url, self.lan.pin)

    def show_lan_qr(self, url: str, pin: str):
        """The phone's way in: scan the code, accept the certificate once, type the PIN."""
        from .lan_qr import build
        self._lan_dialog = build(self, url, pin)
        self._lan_dialog.show()

    def sync_cloud(self, manual: bool = False):
        """Back the book up now, on a worker thread so the console never waits."""
        if self.cloud is None:
            if manual:
                self.js(f"G.attNotice({json.dumps('Cloud backup needs face memory, which is unavailable.')}, true)")
            return
        if not self.cloud.configured:
            if manual:
                msg = ("Cloud backup is off. Set KLIM_CLOUDFLARE_TOKEN and KLIM_CLOUDFLARE_ACCOUNT to a "
                       "Cloudflare API token and account id, then restart Klim.")
                self.log("CLOUD", msg)
                self.js(f"G.attNotice({json.dumps(msg)}, true)")
            return
        if self._clouding:
            if manual:
                self.js(f"G.attNotice({json.dumps('A backup is already running.')})")
            return
        self._clouding = self._cloud_manual = manual
        if manual:
            self.js(f"G.attNotice({json.dumps('Backing up to Cloudflare…')})")
        threading.Thread(target=self._cloud_worker, daemon=True).start()

    def _cloud_worker(self):
        try:
            result = self.cloud.sync()
        except Exception as e:
            result = {"ok": False, "error": " ".join(str(e).split()) or type(e).__name__}
        self.sig.cloudDone.emit(result)

    def restore_cloud(self, confirm: bool = False):
        """Pull the Cloudflare copy back into this book. Merges: fills, never overwrites.

        A book that already holds attendance is only merged once the console is asked to
        confirm, so a mistyped command cannot rewrite a live roster in place.
        """
        if self.cloud is None:
            self.js(f"G.attNotice({json.dumps('Cloud backup needs face memory, which is unavailable.')}, true)")
            return
        if not self.cloud.configured:
            msg = ("Cloud backup is off. Set KLIM_CLOUDFLARE_TOKEN and KLIM_CLOUDFLARE_ACCOUNT to restore from it.")
            self.log("CLOUD", msg)
            self.js(f"G.attNotice({json.dumps(msg)}, true)")
            return
        if self._clouding:
            self.js(f"G.attNotice({json.dumps('A backup is already running.')})")
            return
        self._clouding = self._cloud_manual = True
        self.js(f"G.attNotice({json.dumps('Restoring from Cloudflare…')})")
        threading.Thread(target=self._restore_worker, args=(confirm,), daemon=True).start()

    def _restore_worker(self, confirm: bool = False):
        try:
            result = self.cloud.restore(confirm=confirm)
        except Exception as e:
            result = {"ok": False, "error": " ".join(str(e).split()) or type(e).__name__}
        self.sig.cloudDone.emit(result)

    def on_cloud_done(self, result: dict):
        manual, self._cloud_manual, self._clouding = self._cloud_manual, False, False
        if result.get("needs_confirmation"):
            local = result.get("local") or {}
            msg = (f"This book already holds {int(local.get('people') or 0)} people and "
                   f"{int(local.get('events') or 0)} punches. Type :restore confirm to merge "
                   f"the Cloudflare copy into it.")
            self.log("CLOUD", msg)
            if manual:
                self.js(f"G.attNotice({json.dumps('Book is not empty - type :restore confirm')}, true)")
            self.push_state()
            return
        if result.get("ok") and result.get("restored"):
            self.log("CLOUD", f"Restored from Cloudflare · {result.get('people', 0)} people added, "
                              f"{result.get('people_reused', 0)} already here · "
                              f"{result.get('events', 0)} events · taken {result.get('taken_at', '')}")
            if manual:
                self.js(f"G.attNotice({json.dumps('Restored from Cloudflare')})")
        elif result.get("ok"):
            self.log("CLOUD", f"Cloudflare backup · {result.get('people', 0)} people · "
                              f"{int(result.get('pushed') or 0)} new events · "
                              f"{float(result.get('seconds') or 0):.1f}s")
            if manual:
                self.js(f"G.attNotice({json.dumps('Backed up to Cloudflare')})")
        elif not result.get("busy"):
            msg = str(result.get("error") or "Backup failed.")
            self.log("CLOUD", msg, "alert")
            if manual:
                self.js(f"G.attNotice({json.dumps(msg[:140])}, true)")
        self.push_state()

    def set_mode(self, mode: str):
        if mode not in ("live", "images", "memory", "attendance"):
            mode = "live"
        if mode != "live":
            self.feed_full = False
        self._mem_mode_changed = True
        self.mode = mode
        self._sync_views()
        x, y, w, h = self._hole
        for wdg in (self.grid, self.imageview):
            wdg.setGeometry(x, y, w, h)
            wdg.raise_()
        self.push_state()

    def on_lab_changed(self):
        self.imageview.update()
        if self.mode == "images":
            self.push_state()

    def on_command(self, text: str):
        from ..assistant.keys import mask
        self.log("OPERATOR", mask(text), "op")
        if text.lower().startswith(":model"):
            from ..assistant import keys as _keys
            from ..assistant import openrouter as _orr
            want = text[6:].strip()
            if want:
                _orr.MODEL = want
                _keys.save("or_model", want)
                self.observer.reset()
            self.log("OBSERVER", f"model {_orr.MODEL}")
            self.js(f"G.say({json.dumps('MODEL ' + _orr.MODEL.split('/')[-1].upper())})")
            return
        if text.lower().startswith(":recogniser") or text.lower().startswith(":recognizer"):
            from ..assistant import keys as _keys
            from ..inference.models import recogniser_profile
            want = text.split(None, 1)[1].strip().lower() if len(text.split()) > 1 else ""
            want = {"fused": "full", "arcface": "lite"}.get(want, want)
            if want in ("full", "lite"):
                _keys.save("recogniser", want)
                self.log("MEMORY", f"recogniser set to KlimFaces {want}: applies at next start (face memory is "
                                   "converted automatically from its stored photos)")
                self.js("G.say('RESTART TO APPLY')")
            else:
                self.log("MEMORY", f"recogniser {recogniser_profile().display} · options: :recogniser full "
                                   "(strongest, default) | :recogniser lite (faster in dense crowds)")
            return
        if text.lower().startswith(":threshold"):
            mem = getattr(self.hub, "memory", None)
            if mem is None:
                self.log("MEMORY", "no face memory, so there is no threshold to set")
                return
            from ..inference.models import recogniser_profile
            want = text[10:].strip()
            if not want:
                self.log("MEMORY", f"match threshold {mem.th.match:.3f} "
                                   f"(recogniser default {recogniser_profile().match:.3f}: "
                                   ":threshold 0.55 to set a measured one)")
                self.js(f"G.say({json.dumps('THRESHOLD ' + format(mem.th.match, '.3f'))})")
                return
            applied = mem.set_match_threshold(want)
            if applied is None:
                self.log("MEMORY", f"threshold {want!r} is not a number between 0 and 1; unchanged at "
                                   f"{mem.th.match:.3f}")
                self.js(f"G.say({json.dumps('THRESHOLD UNCHANGED')})")
                return
            self.log("MEMORY", f"match threshold set to {applied:.3f} (saved; applies to the running "
                               "gate at once)")
            self.js(f"G.say({json.dumps('THRESHOLD ' + format(applied, '.3f'))})")
            return
        if text.lower().startswith(":restore"):
            rest = text[len(":restore"):].strip().lower()
            if rest and rest not in ("confirm", "yes", "merge"):
                self.log("CLOUD", f"{text.strip()} is not a restore option; :restore checks the copy, "
                                  f":restore confirm merges it into this book.")
                self.js(f"G.say({json.dumps('RESTORE: USE :RESTORE CONFIRM')})")
                return
            self.restore_cloud(confirm=bool(rest))
            return
        if text.lower() == ":consent" or text.lower().startswith(":consent "):
            from ..assistant import consent
            want = text[8:].strip().lower()
            if want in ("yes", "on", "agree"):
                consent.grant()
                self.log("OBSERVER", "external AI consent recorded for this Windows account")
                self.js("G.say('CONSENT RECORDED')")
            elif want in ("off", "no", "revoke"):
                consent.revoke()
                self.log("OBSERVER", "external AI consent withdrawn; the observer will not send anything")
                self.js("G.say('CONSENT WITHDRAWN')")
            else:
                self.log("OBSERVER", consent.DISCLOSURE)
                self.log("OBSERVER", "type :consent yes to agree, or :consent off to withdraw")
                self.js("G.say('TYPE :CONSENT YES')")
            return
        if text.lower().startswith(":key "):
            which = self.observer.set_api_key(text[5:].strip())
            self.log("OBSERVER", f"{which} key stored (encrypted, this PC only) · model {self.observer.model_name}")
            self.log("OBSERVER", "questions are sent to the provider only after :consent yes (type :consent to read)")
            self.js("G.say('KEY ACCEPTED · :CONSENT TO ENABLE')")
            return
        if text.lower().startswith(":confirm") or text.lower().startswith(":cancel"):
            parts = text.split()
            if len(parts) < 2 or not parts[1].isdigit():
                self.log("OBSERVER", "usage: :confirm <id> or :cancel <id> (see :pending)")
                return
            if text.lower().startswith(":cancel"):
                out = self.observer.cancel(int(parts[1]))
                self.log("OBSERVER", f"cancelled pending action {parts[1]}" if out["found"]
                                       else f"no pending action {parts[1]}")
                return
            out = self.observer.confirm(int(parts[1]))
            if out.get("ok"):
                self.log("OBSERVER", f"confirmed {out['tool']}: {json.dumps(out['result'], default=str)[:300]}")
            else:
                self.log("OBSERVER", out.get("error", "confirmation failed"), "alert")
            self.push_state()
            return
        if text.lower() == ":diag":
            o = self.hub.overview()
            s = o["system"]
            self.log("DIAG", f"up {s['uptime_s']}s · CPU {s['cpu_pct']:.0f}% of one core · RAM {s['rss_mb']:.0f} MB · "
                              f"threads {s['threads']} · feeds {len(o['feeds'])} · GPU {s.get('gpu_error') or 'ok'}")
            for row in self.hub.feed_status():
                self.log("DIAG", f"{row['feed']} {row['status']} {row['capture_fps']:.1f}/{row['analysis_fps']:.1f} fps "
                                  f"· {row['latency_ms']} ms · drop {row['dropped_frames']} · {row['inference']} "
                                  f"· faults {row['faults']}" + (f" · {row['error']}" if row['error'] else ""))
            self.js("G.say('DIAGNOSTICS LOGGED')")
            return
        if text.lower() == ":pending":
            rows = self.observer.pending_actions()
            if not rows:
                self.log("OBSERVER", "no action is waiting for confirmation")
            for row in rows:
                self.log("OBSERVER", f"#{row['id']} {row['tool']} {json.dumps(row['arguments'], default=str)[:200]} "
                                       f"({row['age_s']}s) - :confirm {row['id']} or :cancel {row['id']}")
            return
        if text.lower().startswith(":punch "):
            if self.attendance is None:
                self.log("ATTENDANCE", "face memory is unavailable, so attendance cannot run")
                return
            parts = text.split(None, 3)
            if len(parts) < 4:
                self.log("ATTENDANCE", "usage: :punch <P-0003|label> <in|out> <reason>")
                return
            pid = self.hub.parse_person(parts[1])
            try:
                ev = self.attendance.manual_punch(pid, parts[2], parts[3], self.operator_name())
                self.log("ATTENDANCE", f"manual {ev['kind']} for {parts[1]} by {self.operator_name()}")
                self.js(f"G.say('MANUAL {ev['kind'].upper()} RECORDED')")
                self.push_state()
            except Exception as e:
                self.log("ATTENDANCE", str(e), "alert")
                self.js(f"G.say({json.dumps(str(e)[:60].upper())})")
            return
        if text.lower().startswith(":correct "):
            if self.attendance is None:
                self.log("ATTENDANCE", "face memory is unavailable, so attendance cannot run")
                return
            parts = text.split(None, 3)
            if len(parts) < 4 or parts[2].lower() not in ("in", "out"):
                self.log("ATTENDANCE", "usage: :correct <punch id> <in|out> <reason> (see :punches)")
                return
            try:
                ev = self.attendance.correct_event(int(parts[1]), parts[3], self.operator_name(), parts[2])
                self.log("ATTENDANCE", f"punch {parts[1]} corrected to {ev['kind']} by {self.operator_name()}")
                self.js(f"G.say('PUNCH {parts[1]} CORRECTED')")
                self.push_state()
            except Exception as e:
                self.log("ATTENDANCE", str(e), "alert")
                self.js(f"G.say({json.dumps(str(e)[:60].upper())})")
            return
        if text.lower().startswith(":punches"):
            if self.attendance is None:
                self.log("ATTENDANCE", "face memory is unavailable, so attendance cannot run")
                return
            for ev in self.attendance.events(limit=12):
                tag = "MANUAL" if ev["manual"] else ("AUTO" if ev["auto"] else "CAMERA")
                who = f"{ev['clock']} {ev['name']} {ev['kind'].upper()} #{ev['id']} {tag}"
                if ev["reason"]:
                    who += f" - {ev['reason']} ({ev['operator']})"
                self.log("ATTENDANCE", who)
            return
        if self.observer.busy:
            self.js("G.say('PROCESSING PREVIOUS COMMAND')")
            return
        if self._local_command(text):
            return
        self.js("G.busy(true)")
        self.observer.ask(text)

    def _local_command(self, text: str) -> bool:
        t = text.strip().lower()
        if not t.startswith(":"):
            return False
        m = re.match(r":(\w+)\s*(on|off)?$", t)
        if not m:
            return False
        word, onoff = m.groups()
        if word == "snap":
            path = self.snapshot(self.selected)
            self.js(f"G.say({json.dumps('SNAPSHOT SAVED' if path else 'NO FEED SELECTED')})")
            return True
        if word in LAYER_HELP:
            setattr(self.layers, word, onoff != "off" if onoff else not getattr(self.layers, word))
            if getattr(self.layers, word) and word in Hub.MESH_LAYERS:
                for x in self.hub.feeds.values():
                    x.settings.landmarks = True
            self.js(f"G.say({json.dumps(word.upper() + (' ENABLED' if getattr(self.layers, word) else ' DISABLED'))})")
        elif word in ("hud", "machine"):
            self.layers.style = word
            self.js(f"G.say({json.dumps(word.upper() + ' MODE')})")
        elif word == "track":
            self.hub.set_tracking(None, onoff != "off")
            self.js("G.say('TRACKING " + ("DISENGAGED" if onoff == "off" else "ENGAGED") + "')")
        elif word == "reset":
            self.observer.reset()
            self.js("G.say('CONTEXT CLEARED')")
        else:
            return False
        return True

    def on_reply(self, head: str, body: str):
        self.js("G.busy(false); G.status('')")
        self.js(f"G.say({json.dumps(head)})")
        self.log("OBSERVER", head, "ai")
        for ln in body.splitlines():
            if ln.strip():
                self.log("·", ln.strip(), "ai")

    def on_observer_error(self, msg: str):
        self.js("G.busy(false); G.status('')")
        if msg == "busy":
            return
        self.js(f"G.say({json.dumps(msg.split(' — ')[0])})")
        self.log("FAULT", msg, "alert")

    def on_render(self):
        if self.mode in ("live", "attendance"):
            self.grid.refresh()

    def on_tick(self):
        self.hub.tick()
        events, alerts = self.hub.drain()
        for e in events:
            self.log(e.kind.upper(), f"FEED-{e.feed_id:02d}" + (f"/S{e.subject:02d}" if e.subject else "") + f" {e.text}",
                     "alert" if e.kind in ("signal_lost",) else "")
        for a in alerts:
            self.log("ALERT", f"{a.title}: {a.text}", "alert")
            self.js(f"G.alert({json.dumps(a.title)}, {json.dumps(a.text)})")
            if self.tray is not None and not self.isActiveWindow():
                self.tray.showMessage(f"KLIM · {a.title}", a.text, QSystemTrayIcon.MessageIcon.Warning, 6000)
        self._announce(events)
        while self.hub.ui_actions:
            act = self.hub.ui_actions.popleft()
            if act.get("action") == "focus":
                self.select_feed(act["feed"])
            elif act.get("action") == "snapshot":
                path = self.snapshot(act.get("feed") or self.selected)
                act["result"] = path

    def _announce(self, events):
        now = time.monotonic()
        for e in events:
            line = None
            if e.kind == "recognized" and e.person:
                info = self.hub.person_info(e.person)
                if info and info["label"] and now - self._said.get(("p", e.person), -1e9) > 300:
                    line, key = f"{info['label']} IDENTIFIED", ("p", e.person)
            elif e.kind == "transit" and e.person:
                if now - self._said.get(("t", e.person), -1e9) > 120:
                    line, key = f"{self.hub.person_name(e.person)} RELOCATED FEED {e.feed_id:02d}", ("t", e.person)
            elif e.kind == "new_person":
                if now - self._said.get("new", -1e9) > 30:
                    line, key = "NEW SUBJECT ENROLLED", "new"
            if line and now - self._last_say > 4:
                self._said[key] = now
                self._last_say = now
                self.js(f"G.say({json.dumps(line.upper())})")

    def snapshot(self, fid: int | None) -> str | None:
        v = next((v for v in self.grid.views if v.feed.id == fid), None)
        if v is None:
            return None
        d = Path.home() / "Pictures" / "Klim"
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{v.feed.name}_{time.strftime('%Y%m%d_%H%M%S')}.png"
        v.grab().save(str(path))
        self.log("SNAPSHOT", str(path))
        return str(path)

    def push_state(self):
        if not self._page_ready:
            return
        now = time.monotonic()
        feeds = []
        for f in self.hub.feeds.values():
            st = f.stats
            r = f.latest()
            feeds.append({
                "id": f.id, "name": f.name, "label": f.spec.label.upper()[:28], "kind": f.spec.kind.value,
                "status": st.status.value, "fps": f"{st.fps:.0f}", "afps": f"{r.process_fps:.0f}" if r else "0",
                "lat": f"{r.latency_ms:.0f}" if r else "--", "tracking": f.tracking, "paused": f.capture.paused,
                "small": f.settings.small_faces, "landmarks": f.settings.landmarks, "reconnects": st.reconnects,
                "dropped": st.dropped, "res": f"{st.width}x{st.height}" if st.width else "",
                "session_s": now - f.tracker.started_at if f.tracking and f.tracker.started_at else 0,
                "total": f.tracker.total_subjects, "faces": len(r.faces) if r else 0,
                "spark": [n for _, n in list(self.hub.activity.get(f.id, ()))[-300:]][::5],
                "faults": f.faults})
        open_cams = {int(f.spec.ref) for f in self.hub.feeds.values() if f.spec.kind == Kind.CAMERA}
        state = {
            "mode": self.mode, "selected": self.selected, "feeds": feeds,
            "sources": [{"index": c.index, "name": c.name, "w": c.width, "h": c.height, "available": c.available,
                         "open": c.index in open_cams} for c in self.cameras],
            "layers": self.layers.as_dict(), "focus": list(self.hub.focus) if self.hub.focus else None,
            "system": self._system(),
        }
        state["memory_summary"] = self.memory_panel.summary()
        if self.cloud is not None:
            state["cloud"] = self.cloud.status()
        if self.mode == "live":
            state["subjects"], state["inspector"] = self._subjects()
        elif self.mode == "memory":
            mp = self.memory_panel.payload(self.hub._live_people())
            if mp is not getattr(self, "_mem_sent", None) or getattr(self, "_mem_mode_changed", True):
                state["memory"] = mp
                self._mem_sent = mp
                self._mem_mode_changed = False
        elif self.mode == "images":
            state["images"], state["lab"] = self.lab.payload()
        state["lan"] = self.lan.status() if self.lan is not None else None
        if self.mode == "attendance" and self.attendance is not None:
            att = self.attendance.state()
            if att["sig"] != self._att_sent:
                state["attendance"] = att
                self._att_sent = att["sig"]
            live = self.hub.feeds.get(self.selected)
            frame = live.latest() if live else None
            state["attendance_now"] = sorted({t.person_id for t in (frame.tracks if frame else [])
                                              if t.visible and t.person_id is not None})
        self.js(f"G.state({json.dumps(state, default=str)})")
        if self._log_buf:
            self.js(f"G.log({json.dumps(self._log_buf)})")
            self._log_buf = []

    def _subjects(self):
        f = self.hub.feeds.get(self.selected) if self.selected else None
        if not f:
            return [], None
        r = f.latest()
        if not r:
            return [], None
        now = time.monotonic()
        subs, insp = [], None
        tracks = [t for t in r.tracks if not t.suppressed and
                  (t.state != "lost" or now - t.last_seen < 10 or self.hub.focus == (f.id, t.id))]
        for t in sorted(tracks, key=lambda t: (not t.visible, t.state == "lost", -t.last_seen))[:12]:
            if t.suppressed:
                continue
            g = t.face.gaze
            gaze = None
            if g is not None and t.visible:
                gaze = "CAMERA" if g.reliable and abs(g.yaw) < 12 and abs(g.pitch) < 12 else f"{g.yaw:+.0f}°/{g.pitch:+.0f}°"
            subs.append({"id": t.id, "label": t.label, "state": "occluded" if t.state == "coasting" else t.state,
                         "visible": t.visible, "age": now - t.first_seen, "reacq": t.reacquired, "gaze": gaze,
                         "quality": t.face.quality.get("overall", 0), "person": self.hub.person_name(t.person_id),
                         "pid": t.person_id, "mem": t.memory_state, "pscore": f"{t.person_score:.2f}"})
            if self.hub.focus == (f.id, t.id):
                fc = t.face
                insp = {"id": t.id, "feed": f.id, "label": t.label, "state": "occluded" if t.state == "coasting" else t.state,
                        "person": self.hub.person_name(t.person_id), "pid": t.person_id, "mem": t.memory_state,
                        "pscore": f"{t.person_score:.2f}",
                        "size": int(fc.box[3]), "score": f"{fc.score:.2f}", "trunc": fc.truncated,
                        "quality": {k: v for k, v in fc.quality.items() if k != "detection"}}
                if fc.pose:
                    insp["pose"] = [f"{fc.pose.yaw:+.0f}", f"{fc.pose.pitch:+.0f}", f"{fc.pose.roll:+.0f}"]
                if g:
                    insp["gaze"] = gaze or "--"
                    insp["at_cam"] = gaze == "CAMERA"
                if fc.eye_open:
                    insp["eyes"] = f"R {fc.eye_open[0]:.2f} · L {fc.eye_open[1]:.2f}"
                if fc.blend:
                    top = sorted(((k, v) for k, v in fc.blend.items() if k != "_neutral"), key=lambda kv: -kv[1])[:2]
                    insp["expr"] = " · ".join(f"{k[:14]} {v:.2f}" for k, v in top)
        return subs, insp

    def _system(self) -> dict:
        prov = next((f.provider for f in self.hub.feeds.values() if f.provider), "")
        up = int(time.time() - self.hub.started)
        from .. import __version__
        return {"cpu": f"{psutil.cpu_percent(None):.0f}", "ram": f"{psutil.virtual_memory().percent:.0f}",
                "version": __version__, "demo": self.demo,
                "proc": f"{self._proc.memory_info().rss / 2**20:.0f}",
                "provider": "DIRECTML" if "Dml" in prov else ("CPU" if prov else "IDLE"),
                "gpu": self.args.gpu_name,
                "observer": self.observer.status()["label"]
                + (f" · ${self.observer.spent:.4f}" if self.observer.spent else ""),
                "watches": sum(1 for w in self.hub.watches.values() if w.active),
                "uptime": f"{up // 3600:02d}:{up % 3600 // 60:02d}:{up % 60:02d}"}

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def closeEvent(self, e):
        self.render_timer.stop()
        self.state_timer.stop()
        self.tick_timer.stop()
        if self.cloud_timer is not None:
            self.cloud_timer.stop()
        for fid in list(self.hub.feeds):
            self.hub.feeds[fid].stop()
        if self.cloud is not None:
            self.cloud.close()
        if self.hub.memory is not None:
            self.hub.memory.close()
        if self.lan is not None:
            self.lan.stop()
        super().closeEvent(e)


def _short_url(u: str) -> str:
    u = re.sub(r"//[^@/]*@", "//", u)
    return u.split("://", 1)[-1][:40]
