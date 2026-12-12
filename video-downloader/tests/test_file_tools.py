from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from videodownloader.config import Settings  # noqa: E402
from videodownloader.file_tools import PartialFile, can_power_off, power_countdown  # noqa: E402
from videodownloader.gui import MainWindow  # noqa: E402
from videodownloader.service.batch import (  # noqa: E402
    BatchItemEvent,
    BatchItemStatus,
    BatchSummary,
)


class FileToolsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent / "runtime")
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_restore_only_unfinished_and_never_restore_power_action(self):
        path = self.directory / "queue.session"
        window = MainWindow(Settings(), session_path=path)
        urls = ("https://a.test/done", "https://b.test/x?token=secret")
        window.file_urls.setPlainText("\n".join(urls))
        window.file_save_dir_edit.setText(str(self.directory))
        window.file_concurrency.setValue(3)
        window.file_power.setCurrentIndex(2)
        window._prepare_file_table(urls)
        window._file_item_finished(BatchItemEvent(1, 2, urls[0], BatchItemStatus.SUCCEEDED))
        window.close()
        self.assertNotIn(b"secret", path.read_bytes())
        restored = MainWindow(Settings(), session_path=path)
        self.addCleanup(restored.close)
        self.assertEqual(restored.file_urls.toPlainText(), urls[1])
        self.assertEqual(restored.file_power.currentIndex(), 0)
        self.assertEqual(restored.file_concurrency.value(), 3)
        self.assertEqual(restored.file_save_dir_edit.text(), str(self.directory))
        self.assertIsNone(restored.worker)
        restored.reset_file_batch_state()
        self.assertFalse(path.exists())

    def test_redownload_maps_worker_to_selected_row_and_keeps_failures(self):
        window = MainWindow(Settings())
        self.addCleanup(window.close)
        urls = ("https://a.test/a", "https://b.test/b")
        window.file_urls.setPlainText("\n".join(urls))
        window._prepare_file_table(urls)
        window._file_item_finished(BatchItemEvent(1, 2, urls[0], BatchItemStatus.FAILED))
        window._file_item_finished(BatchItemEvent(2, 2, urls[1], BatchItemStatus.SKIPPED))
        window.file_table.selectRow(1)
        with patch.object(window, "_start_worker") as start:
            window.file_again.click()
            worker = start.call_args.args[0]
            self.assertEqual(worker.urls, (urls[1],))
            self.assertEqual(worker.force_urls, {urls[1]})
            window.worker = worker
            worker.item_started.emit(1, 1, urls[1])
            with patch.object(worker, "control_item") as control:
                window.file_reconnect_button.click()
                control.assert_called_once_with(1, reconnect=True)
            worker.item_finished.emit(BatchItemEvent(1, 1, urls[1], BatchItemStatus.SUCCEEDED))
            worker.summary_ready.emit(BatchSummary(total=1, succeeded=1))
            window._worker_finished()
        self.assertEqual(window.file_table.item(0, 2).text(), "실패")
        self.assertEqual(window.file_table.item(1, 2).text(), "완료")
        self.assertEqual(window._file_failed_urls, [urls[0]])
        with patch(
            "videodownloader.gui.QFileDialog.getSaveFileName",
            return_value=(str(self.directory / "failed.txt"), ""),
        ):
            window.file_export.click()
        self.assertEqual(
            (self.directory / "failed.txt").read_text(encoding="utf-8-sig").strip(), urls[0]
        )

    def test_partial_cleanup_requires_matching_metadata_and_unchanged_file(self):
        part = self.directory / (".file-" + "a" * 20 + ".part")
        part.write_bytes(b"abc")
        meta = part.with_suffix(".json")
        meta.write_text(json.dumps({"url_hash": "b" * 64}))
        self.assertIsNone(PartialFile.inspect(part))
        meta.write_text(json.dumps({"url_hash": "a" * 64, "filename": "../../other"}))
        entry = PartialFile.inspect(part)
        part.write_bytes(b"changed")
        with self.assertRaises(OSError):
            entry.remove()
        self.assertTrue(part.exists())
        PartialFile.inspect(part).remove()
        self.assertFalse(part.exists())
        self.assertFalse(meta.exists())

    def test_power_action_requires_success_and_can_be_cancelled(self):
        self.assertTrue(can_power_off(BatchSummary(2, succeeded=1, skipped=1)))
        for summary in [
            BatchSummary(1, skipped=1),
            BatchSummary(2, succeeded=1, failed=1),
            BatchSummary(2, succeeded=1, cancelled_items=1),
            BatchSummary(1, succeeded=1, cancelled=True),
            BatchSummary(1, succeeded=1, warnings=["history"]),
        ]:
            self.assertFalse(can_power_off(summary))
        window = MainWindow(Settings())
        self.addCleanup(window.close)
        with patch("videodownloader.file_tools.request_power") as power:
            QTimer.singleShot(0, lambda: self.app.activeModalWidget().reject())
            power_countdown(window, "shutdown")
            power.assert_not_called()
            start_timer = QTimer.start
            with patch.object(QTimer, "start", lambda timer, interval: start_timer(timer, 0)):
                power_countdown(window, "sleep")
            power.assert_called_once_with("sleep")

    def test_clipboard_appends_only_valid_new_urls(self):
        window = MainWindow(Settings())
        self.addCleanup(window.close)
        window.file_urls.setPlainText("https://a.test/a")
        with patch("videodownloader.gui.QApplication.clipboard") as clipboard:
            clipboard.return_value.text.return_value = (
                "https://a.test/a\nhttps://b.test/file?key=test\ninvalid\nhttps://[bad"
            )
            window._paste_files()
        self.assertEqual(
            window.file_urls.toPlainText(), "https://a.test/a\nhttps://b.test/file?key=test"
        )
