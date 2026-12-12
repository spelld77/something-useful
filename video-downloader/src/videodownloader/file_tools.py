from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from videodownloader.engine.http_file import format_bytes
from videodownloader.service.batch import BatchSummary


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _protect(data: bytes, *, decrypt: bool = False) -> bytes:
    """Keep signed URLs in the current Windows user's DPAPI scope."""
    if os.name != "nt":
        raise OSError("Windows 계정 보호 기능이 필요합니다.")
    buffer = ctypes.create_string_buffer(data)
    source = _Blob(len(data), ctypes.addressof(buffer))
    result = _Blob()
    crypt = ctypes.windll.crypt32
    operation = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


@dataclass(frozen=True)
class FileSession:
    text: str
    directory: str
    concurrency: int
    resume: bool
    forced: list[str]

    def save(self, path: Path) -> None:
        if not self.text.strip():
            path.unlink(missing_ok=True)
            return
        data = _protect(json.dumps(vars(self), ensure_ascii=False).encode())
        path.parent.mkdir(parents=True, exist_ok=True)
        target = QSaveFile(str(path))
        if not target.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError(target.errorString())
        if target.write(data) != len(data) or not target.commit():
            raise OSError(target.errorString())

    @classmethod
    def load(cls, path: Path) -> FileSession:
        return cls(**json.loads(_protect(path.read_bytes(), decrypt=True)))


def disk_free(directory: Path) -> int:
    directory = directory.expanduser().absolute()
    while not directory.exists() and directory.parent != directory:
        directory = directory.parent
    return shutil.disk_usage(directory).free


@dataclass(frozen=True)
class PartialFile:
    path: Path
    name: str
    size: int
    modified: int
    metadata_modified: int

    @classmethod
    def inspect(cls, path: Path) -> PartialFile | None:
        meta = path.with_suffix(".json")
        if not re.fullmatch(r"\.file-[a-f0-9]{20}\.part", path.name):
            return None
        if any(p.is_symlink() or not p.is_file() for p in (path, meta)):
            return None
        info = json.loads(meta.read_text(encoding="utf-8"))
        if not isinstance(info, dict):
            return None
        digest = info.get("url_hash")
        if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
            return None
        if path.name != f".file-{digest[:20]}.part":
            return None
        stat = path.stat()
        return cls(
            path,
            str(info.get("filename") or path.name),
            stat.st_size,
            stat.st_mtime_ns,
            meta.stat().st_mtime_ns,
        )

    def remove(self) -> None:
        if self.inspect(self.path) != self:
            raise OSError("파일이 변경되어 건너뛰었습니다.")
        self.path.unlink()
        self.path.with_suffix(".json").unlink(missing_ok=True)


def manage_partials(parent: QWidget, directory: Path) -> None:
    from datetime import datetime

    files = []
    for path in directory.glob(".file-*.part"):
        try:
            entry = PartialFile.inspect(path)
        except (ValueError, OSError):
            continue
        if entry:
            files.append(entry)
    if not files:
        QMessageBox.information(parent, "임시 파일", f"정리할 부분 파일이 없습니다.\n{directory}")
        return
    files.sort(key=lambda f: f.modified)
    dialog = QDialog(parent)
    dialog.setWindowTitle("임시 파일 관리")
    dialog.resize(660, 380)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(str(directory)))
    table = QTableWidget(len(files), 3)
    table.setHorizontalHeaderLabels(["파일", "받은 용량", "마지막 변경"])
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    for row, entry in enumerate(files):
        stamp = datetime.fromtimestamp(entry.modified / 1e9).strftime("%Y-%m-%d %H:%M")
        for column, value in enumerate((entry.name, format_bytes(entry.size), stamp)):
            table.setItem(row, column, QTableWidgetItem(value))
    table.resizeColumnsToContents()
    table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    layout.addWidget(table)
    button = QPushButton("선택한 임시 파일 삭제")
    button.setEnabled(False)
    table.itemSelectionChanged.connect(lambda: button.setEnabled(bool(table.selectedItems())))
    button.clicked.connect(dialog.accept)
    layout.addWidget(button)
    accepted = dialog.exec()
    dialog.deleteLater()
    if not accepted:
        return
    selected = [files[index.row()] for index in table.selectionModel().selectedRows()]
    size = format_bytes(sum(entry.size for entry in selected))
    answer = QMessageBox.question(
        parent,
        "임시 파일 삭제",
        f"선택한 {len(selected)}개({size})를 영구 삭제할까요?\n"
        "이 파일들은 처음부터 다시 받아야 합니다.",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    if answer != QMessageBox.StandardButton.Yes:
        return
    failed = []
    for entry in selected:
        try:
            entry.remove()
        except (ValueError, OSError):
            failed.append(entry.name)
    if failed:
        QMessageBox.warning(parent, "삭제하지 못한 파일", "\n".join(failed))


def can_power_off(summary: BatchSummary) -> bool:
    return (
        summary.succeeded > 0
        and summary.succeeded + summary.skipped == summary.total
        and not summary.cancelled
        and not summary.warnings
    )


def request_power(action: str) -> None:
    if action == "sleep":
        if not ctypes.windll.powrprof.SetSuspendState(False, False, False):
            raise ctypes.WinError()
    elif action == "shutdown":
        subprocess.run(
            [str(Path(os.environ["SYSTEMROOT"]) / "System32" / "shutdown.exe"), "/s", "/t", "0"],
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )


def power_countdown(parent: QWidget, action: str) -> None:
    dialog = QDialog(parent)
    dialog.setWindowTitle("다운로드 완료")
    layout = QVBoxLayout(dialog)
    label = QLabel()
    layout.addWidget(label)
    cancel = QPushButton("예약 취소")
    cancel.clicked.connect(dialog.reject)
    layout.addWidget(cancel)
    timer = QTimer(dialog)
    remaining = 60
    name = "PC 종료" if action == "shutdown" else "절전 모드"

    def tick() -> None:
        nonlocal remaining
        label.setText(f"{remaining}초 후 {name}을 실행합니다. 작업 중인 문서를 저장하세요.")
        if remaining == 0:
            dialog.accept()
        remaining -= 1

    timer.timeout.connect(tick)
    tick()
    timer.start(1000)
    accepted = dialog.exec()
    timer.stop()
    dialog.deleteLater()
    if accepted:
        try:
            request_power(action)
        except (OSError, subprocess.CalledProcessError) as exc:
            QMessageBox.warning(parent, name, f"실행할 수 없습니다. {exc}")
