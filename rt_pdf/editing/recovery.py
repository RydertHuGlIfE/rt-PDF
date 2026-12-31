"""Private, atomic edit journals. Only replay against the original file version."""
import json
import sys
from dataclasses import fields, replace
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import (
    QFileDevice, QIODevice, QLockFile, QObject, QPointF, QRectF, QSaveFile, QSettings,
    QStandardPaths, QTimer,
)
from PySide6.QtGui import QColor

from rt_pdf.editing.annotations import AnnotationStroke, ToolType
from rt_pdf.editing.text_editor import TextEditOp


def directory():
    if sys.platform == "win32":
        # Native QSettings points to the registry on Windows.
        return Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)) / "recovery"
    return Path(QSettings("rt-PDF", "rt-PDF").fileName()).parent / "recovery"


def version(path):
    stat = Path(path).stat()
    return [stat.st_size, stat.st_mtime_ns]


def journal_lock(path):
    lock = QLockFile(str(path) + ".lock")
    lock.setStaleLockTime(0)  # A running reader can hold this file indefinitely.
    return lock


def encode(value):
    if isinstance(value, QPointF):
        return {"point": [value.x(), value.y()]}
    if isinstance(value, QRectF):
        return {"rect": value.getRect()}
    if isinstance(value, QColor):
        return {"color": value.getRgbF()}
    if isinstance(value, ToolType):
        return {"tool": value.value}
    if isinstance(value, (TextEditOp, AnnotationStroke)):
        return {f.name: getattr(value, f.name) for f in fields(value) if f.name != "embedded_face"}
    raise TypeError(type(value).__name__)


def decode(value):
    if len(value) == 1:
        if "point" in value:
            return QPointF(*value["point"])
        if "rect" in value:
            return QRectF(*value["rect"])
        if "color" in value:
            return QColor.fromRgbF(*value["color"])
        if "tool" in value:
            return ToolType(value["tool"])
    return value


class Draft(QObject):
    def __init__(self, viewer):
        super().__init__(viewer)
        self.viewer = viewer
        self.path = directory() / (uuid4().hex + ".json")
        self.lock = None
        self.typing = False
        self.track_source()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.flush)
        viewer.documentLoaded.connect(self.track_source)
        viewer.dirtyChanged.connect(self.flush)
        viewer.inline_editor.draftChanged.connect(self.schedule)
        viewer.inline_editor.cancelled.connect(self.flush)

    def schedule(self):
        self.typing = True
        if not self.timer.isActive():
            self.timer.start(300)

    def track_source(self):
        # Undoing the last change must not adopt a newer file version from disk.
        try:
            self.source = version(self.viewer.current_pdf_path)
        except OSError:
            self.source = None

    def discard(self):
        self.timer.stop()
        try:
            self.path.unlink(missing_ok=True)
        except OSError as error:
            self.viewer.window().statusBar().showMessage(f"Could not clear recovery copy — {error}")
            return False
        if self.lock:
            self.lock.unlock()
            self.lock = None
        return True

    def flush(self):
        self.timer.stop()
        v = self.viewer
        try:
            text = iter(v.text_manager.undo_stack)
            ink = iter(v.ann_manager.undo_stack)
            operations = [("edit", next(text)[3]) if source == "text" else next(ink)
                          for source in v._undo_sources]
            if not v.inline_editor.op:
                self.typing = False
            if self.typing:
                operations.append(("edit", v.inline_editor.snapshot()))
            if not operations:
                return self.discard()
            if not self.lock:
                self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                lock = journal_lock(self.path)
                if not lock.tryLock(0):
                    raise OSError("Cannot lock draft")
                self.lock = lock
            draft = {"source": str(v.current_pdf_path), "version": self.source,
                     "page": v.current_page, "operations": operations}
            data = json.dumps(draft, default=encode, ensure_ascii=False, separators=(",", ":")).encode()
            out = QSaveFile(str(self.path))
            if not out.open(QIODevice.WriteOnly):
                raise OSError(out.errorString())
            if not out.setPermissions(QFileDevice.ReadOwner | QFileDevice.WriteOwner):
                out.cancelWriting()
                raise OSError("Cannot restrict recovery file permissions")
            if out.write(data) != len(data) or not out.commit():
                raise OSError(out.errorString())
            return True
        except (OSError, TypeError, ValueError, StopIteration) as error:
            v.window().statusBar().showMessage(f"Could not update recovery copy — {error}")
            return False

    def replay(self, data):
        v = self.viewer
        manager = v.text_manager
        for action, values in data["operations"]:
            if action == "edit":
                op = TextEditOp(**values)
                if op.is_new:
                    manager._new_counter = max(manager._new_counter, int(op.span_id.split(":")[-1]))
                else:
                    spans = manager.spans(op.page_index)
                    op.embedded_face = next(sp.embedded_face for sp in spans if sp.span_id == op.span_id)
                if manager.commit_edit(op):
                    v._undo_sources.append("text")
            elif action == "note":
                before, after = values
                v.ann_manager.set_note(AnnotationStroke(**before), after["text"])
                v._undo_sources.append("ann")
            else:
                stroke = AnnotationStroke(**values)
                if action == "add":
                    v.ann_manager.add_stroke(stroke)
                elif action == "remove":
                    candidates = v.ann_manager.pages_annotations.get(stroke.page_index, [])
                    if "xref" not in values and stroke.boxes:
                        # Drafts from before Study had no native annotation references.
                        stroke = next((s for s in candidates if replace(s, xref=0, text="") == stroke), stroke)
                    if stroke not in candidates:
                        raise ValueError("Could not match removed annotation")
                    v.ann_manager.remove_stroke(stroke)
                else:
                    raise ValueError("Invalid recovery operation")
                v._undo_sources.append("ann")
        v._text_changed()
        v.scroll_to_page(data["page"], animate=False)
        v.dirtyChanged.emit(bool(v._undo_sources))


def restore(window):
    restored = 0
    skipped = 0
    for path in list(directory().glob("*.json")):
        lock = journal_lock(path)
        if not lock.tryLock(0):
            continue
        page = None
        try:
            data = json.loads(path.read_text(encoding="utf8"), object_hook=decode)
            if version(data["source"]) != data["version"]:
                skipped += 1
                continue
            page = window.open_document(data["source"])
            if page is None:
                skipped += 1
                continue
            page.draft.replay(data)
            if page.draft.path.exists() or not page.viewer._undo_sources:
                path.unlink()
            restored += 1
        except (OSError, ValueError, TypeError, KeyError, IndexError, StopIteration, AttributeError):
            skipped += 1
            if page and not page.property("dirty"):
                window.close_tab(window.pages.indexOf(page), remember=False)
        finally:
            lock.unlock()
    if restored or skipped:
        label = "document" if restored == 1 else "documents"
        message = f"Recovered {restored} unsaved {label}. Review before saving." if restored else ""
        if skipped:
            label = "draft" if skipped == 1 else "drafts"
            message += f" Kept {skipped} {label} in {directory()}. Check for changed or missing originals."
        window.statusBar().showMessage(message.strip())
    return restored
