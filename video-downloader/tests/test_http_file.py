from __future__ import annotations

import io
import json
import threading
import time
import unittest
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from videodownloader.config import FileDownloadConfig
from videodownloader.engine.http_file import (
    FilenameRegistry,
    HttpFileEngine,
    SpaceReservation,
    is_unexpected_html,
    response_filename,
    safe_filename,
)
from videodownloader.models import DownloadResult, ErrorKind, Job
from videodownloader.service.batch import BatchItemEvent, BatchItemStatus, BatchSummary
from videodownloader.service.file_batch import FileBatchService
from videodownloader.storage.file_history import FileHistoryStore
from videodownloader.storage.history import url_fingerprint

PAYLOAD = (b"direct-file-content-" * 4096) + b"end"
RUNTIME_DIR = Path(__file__).parent / "runtime"


class DownloadHandler(BaseHTTPRequestHandler):
    range_seen = False
    stall_requests = 0
    stall_lock = threading.Lock()

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/file")
            self.end_headers()
            return
        if self.path == "/html":
            body = b"<html><body>login</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/missing":
            self.send_error(404)
            return
        if self.path == "/empty":
            self.send_response(204)
            self.end_headers()
            return
        if self.path == "/brief-pause":
            self.send_response(200)
            self.send_header("Content-Length", str(len(PAYLOAD)))
            self.end_headers()
            self.wfile.write(PAYLOAD[:1024])
            self.wfile.flush()
            time.sleep(2.3)
            self.wfile.write(PAYLOAD[1024:])
            return
        if self.path in {"/file", "/range", "/stall-once"}:
            if self.path == "/stall-once":
                with type(self).stall_lock:
                    type(self).stall_requests += 1
                    should_stall = type(self).stall_requests == 1
                if should_stall:
                    self.send_response(200)
                    self.send_header("Content-Type", "video/mp4")
                    self.send_header("Content-Length", str(len(PAYLOAD)))
                    self.send_header("Content-Disposition", "attachment; filename=movie.mp4")
                    self.end_headers()
                    self.wfile.write(PAYLOAD[:1024])
                    self.wfile.flush()
                    time.sleep(1.25)
                    return
            start = 0
            range_header = self.headers.get("Range", "")
            if self.path == "/range" and range_header.startswith("bytes="):
                start = int(range_header.removeprefix("bytes=").removesuffix("-"))
                type(self).range_seen = True
                self.send_response(206)
                self.send_header(
                    "Content-Range", f"bytes {start}-{len(PAYLOAD) - 1}/{len(PAYLOAD)}"
                )
            else:
                self.send_response(200)
            body = PAYLOAD[start:]
            self.send_header("Content-Type", "application/pdf")
            self.send_header("ETag", '"test-etag"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header(
                "Content-Disposition",
                "attachment; filename*=UTF-8''report-%ED%95%9C%EA%B8%80.pdf",
            )
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(500)

    def log_message(self, _format: str, *_args: object) -> None:
        return


class HttpFileEngineTests(unittest.TestCase):
    def test_recent_speed_recovers_and_slow_retry_is_opt_in(self) -> None:
        clock = [100.0]

        class TimedResponse:
            def __init__(self, steps):
                self.steps = iter(steps)

            def read1(self, size):
                step = next(self.steps, None)
                if step is None:
                    return b""
                duration, count = step
                clock[0] += duration
                return b"x" * count

        events = []
        with patch("videodownloader.engine.http_file.time.monotonic", side_effect=lambda: clock[0]):
            result = self._engine()._stream_response(
                TimedResponse([(10, 1024)] + [(1, 1024 * 1024)] * 8),
                self.directory / "speed.part",
                self.directory / "speed.bin",
                append=False,
                initial_size=0,
                total_bytes=None,
                on_progress=events.append,
                attempt=1,
                max_attempts=1,
            )
        self.assertTrue(result.success)
        self.assertGreater(events[-1]["speed_bytes"], 900 * 1024)

        for recovery in (False, True):
            events = []
            with patch(
                "videodownloader.engine.http_file.time.monotonic", side_effect=lambda: clock[0]
            ):
                result = self._engine()._stream_response(
                    TimedResponse([(1, 1024)] * 35),
                    self.directory / "slow.part",
                    self.directory / "slow.bin",
                    append=False,
                    initial_size=0,
                    total_bytes=None,
                    on_progress=events.append,
                    attempt=1,
                    max_attempts=2,
                    recover_slow=recovery,
                )
            self.assertEqual(result.success, not recovery)
            if recovery:
                self.assertEqual(result.error_kind, ErrorKind.NETWORK_TRANSIENT)
            else:
                self.assertTrue(any(e.get("phase") == "slow" for e in events))

    def test_pause_over_two_seconds_keeps_original_connection(self) -> None:
        events = []
        result = self._engine().download(
            Job(f"{self.base_url}/brief-pause", mode="file"), on_progress=events.append
        )
        self.assertTrue(result.success)
        self.assertEqual(result.output_path.read_bytes(), PAYLOAD)
        self.assertFalse(any(e.get("phase") == "retrying" for e in events))

    def test_unvalidated_partial_and_changed_416_restart_safely(self) -> None:
        url = "https://example.com/data"
        fingerprint = url_fingerprint(url)
        part = self.directory / f".file-{fingerprint[:20]}.part"
        meta = self.directory / f".file-{fingerprint[:20]}.json"

        class Response:
            status = 200
            headers = {"Content-Length": "4", "ETag": '"new"'}

            def __init__(self):
                self.data = io.BytesIO(b"NEW!")

            def geturl(self):
                return url

            def read1(self, size):
                return self.data.read(size)

            def close(self):
                pass

        for etag in ("", '"old"'):
            part.write_bytes(b"OLD!")
            meta.write_text(
                json.dumps(
                    {
                        "url_hash": fingerprint,
                        "etag": etag,
                        "filename": "data.bin",
                        "total_bytes": 4,
                    }
                )
            )
            engine = self._engine()
            with patch("videodownloader.engine.http_file.build_opener") as opener:
                opener.return_value.open.side_effect = (
                    [
                        HTTPError(
                            url,
                            416,
                            "range",
                            {"Content-Range": "bytes */4", "ETag": '"new"'},
                            io.BytesIO(),
                        ),
                        Response(),
                    ]
                    if etag
                    else [Response()]
                )
                result = engine.download(Job(url, mode="file"))
                self.assertTrue(result.success)
                self.assertEqual(result.output_path.read_bytes(), b"NEW!")
                if not etag:
                    self.assertIsNone(
                        opener.return_value.open.call_args.args[0].get_header("Range")
                    )

    def test_invalid_range_falls_back_to_full_get_with_zero_retries(self) -> None:
        url = "https://example.com/data"
        fingerprint = url_fingerprint(url)
        part = self.directory / f".file-{fingerprint[:20]}.part"
        meta = part.with_suffix(".json")
        for content_range, length in (
            ("bytes 4-7/*", "2"),
            ("bytes 4-5/8", "4"),
            ("bytes 4-8/8", "5"),
            ("bytes 4-7/8", "2"),
        ):
            with self.subTest(content_range=content_range, length=length):
                part.write_bytes(b"OLD!")
                meta.write_text(json.dumps({"url_hash": fingerprint, "etag": '"a"'}))
                partial = Mock(
                    status=206,
                    headers={
                        "Content-Range": content_range,
                        "Content-Length": length,
                        "ETag": '"a"',
                    },
                )
                partial.geturl.return_value = url
                full = Mock(status=200, headers={"Content-Length": "8", "ETag": '"a"'})
                full.geturl.return_value = url
                full.read1.side_effect = [b"new file", b""]
                with patch("videodownloader.engine.http_file.build_opener") as opener:
                    get = opener.return_value.open
                    get.side_effect = [partial, full]
                    result = self._engine().download(Job(url, mode="file"))
                self.assertTrue(result.success)
                self.assertEqual(result.output_path.read_bytes(), b"new file")
                self.assertEqual(
                    [c.args[0].get_header("Range") for c in get.call_args_list], ["bytes=4-", None]
                )
                partial.read1.assert_not_called()

    def test_restart_interrupted_after_writing_new_validator(self) -> None:
        url = f"{self.base_url}/file"
        fingerprint = url_fingerprint(url)
        part = self.directory / f".file-{fingerprint[:20]}.part"
        part.write_bytes(b"OLD!")
        meta = part.with_suffix(".json")
        meta.write_text(json.dumps({"url_hash": fingerprint, "etag": '"old"'}))
        engine = self._engine()

        def interrupt(path, metadata):
            HttpFileEngine._write_metadata(path, metadata)
            raise InterruptedError()

        with patch.object(engine, "_write_metadata", side_effect=interrupt):
            result = engine.download(Job(url, mode="file"))
        self.assertFalse(result.success)
        self.assertEqual(json.loads(meta.read_text(encoding="utf-8"))["etag"], '"test-etag"')
        self.assertFalse(part.exists())
        result = self._engine().download(Job(url, mode="file"))
        self.assertEqual(result.output_path.read_bytes(), PAYLOAD)

    def test_cancel_during_final_read_keeps_unknown_length_file_partial(self) -> None:
        url = "https://example.com/data.bin"
        engine = self._engine()
        response = Mock(status=200, headers={})
        response.geturl.return_value = url
        chunks = iter([b"first chunk", b""])

        def read(size):
            chunk = next(chunks)
            if not chunk:
                engine.cancel()
            return chunk

        response.read1.side_effect = read
        with patch("videodownloader.engine.http_file.build_opener") as opener:
            opener.return_value.open.return_value = response
            result = engine.download(Job(url, mode="file"))
        self.assertEqual(result.error_kind, ErrorKind.CANCELLED)
        self.assertFalse((self.directory / "data.bin").exists())
        self.assertEqual(next(self.directory.glob("*.part")).read_bytes(), b"first chunk")
        response.close.assert_called_once()

    def test_partial_response_requires_matching_validator_and_total(self) -> None:
        engine = self._engine()
        metadata = {"etag": '"a"', "total_bytes": 8}
        for headers in (
            {"Content-Range": "bytes 4-7/8"},
            {"Content-Range": "bytes 4-7/8", "ETag": '"b"'},
            {"Content-Range": "bytes 4-8/9", "ETag": '"a"'},
        ):
            self.assertFalse(
                engine._valid_partial_response(SimpleNamespace(headers=headers), 4, metadata)
            )
        self.assertEqual(engine._resume_validator({"etag": 'W/"weak"'}), "")

    def test_chunked_disconnect_is_retried(self) -> None:
        class Broken:
            status = 200
            headers = {}

            def geturl(self):
                return "https://example.com/file"

            def read1(self, size):
                raise IncompleteRead(b"cut")

            def close(self):
                pass

        engine = HttpFileEngine(
            FileDownloadConfig(save_dir=self.directory, retries=1),
            FilenameRegistry(self.directory),
            SpaceReservation(self.directory),
        )
        with (
            patch("videodownloader.engine.http_file.build_opener") as opener,
            patch.object(engine, "_retry_wait"),
        ):
            opener.return_value.open.side_effect = [Broken(), Broken()]
            result = engine.download(Job("https://example.com/file", mode="file"))
            self.assertEqual(result.error_kind, ErrorKind.NETWORK_TRANSIENT)
            self.assertEqual(opener.return_value.open.call_count, 2)

    def test_written_bytes_are_removed_from_space_reservation(self) -> None:
        space = SpaceReservation(self.directory)
        with patch(
            "videodownloader.engine.http_file.shutil.disk_usage",
            side_effect=[SimpleNamespace(free=100), SimpleNamespace(free=40)],
        ):
            self.assertTrue(space.reserve(60))
            space.release(60)
            self.assertTrue(space.reserve(30))

    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), DownloadHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def setUp(self) -> None:
        self.temp_dir = TemporaryDirectory(dir=RUNTIME_DIR)
        self.addCleanup(self.temp_dir.cleanup)
        self.directory = Path(self.temp_dir.name)
        self.settings = FileDownloadConfig(
            save_dir=self.directory,
            retries=0,
            connect_timeout_seconds=3,
            read_timeout_seconds=3,
        )

    def _engine(self) -> HttpFileEngine:
        return HttpFileEngine(
            self.settings,
            FilenameRegistry(self.directory),
            SpaceReservation(self.directory),
        )

    def test_downloads_redirect_and_uses_utf8_content_disposition(self) -> None:
        events: list[dict[str, object]] = []

        result = self._engine().download(
            Job(f"{self.base_url}/redirect", mode="file"),
            on_progress=events.append,
        )

        self.assertTrue(result.success)
        self.assertEqual(result.output_path.name, "report-한글.pdf")  # type: ignore[union-attr]
        self.assertEqual(result.output_path.read_bytes(), PAYLOAD)  # type: ignore[union-attr]
        self.assertTrue(events)
        self.assertEqual(events[-1]["total_bytes"], len(PAYLOAD))

    def test_rejects_unexpected_html_and_http_204(self) -> None:
        html = self._engine().download(Job(f"{self.base_url}/html", mode="file"))
        empty = self._engine().download(Job(f"{self.base_url}/empty", mode="file"))

        self.assertEqual(html.error_kind, ErrorKind.UNEXPECTED_CONTENT)
        self.assertEqual(empty.error_kind, ErrorKind.UNEXPECTED_CONTENT)
        self.assertFalse(tuple(self.directory.glob("*.html")))

    def test_classifies_missing_file(self) -> None:
        result = self._engine().download(Job(f"{self.base_url}/missing", mode="file"))

        self.assertEqual(result.error_kind, ErrorKind.FILE_NOT_FOUND)

    def test_resumes_matching_partial_file_with_range(self) -> None:
        url = f"{self.base_url}/range"
        fingerprint = url_fingerprint(url)
        part = self.directory / f".file-{fingerprint[:20]}.part"
        metadata = self.directory / f".file-{fingerprint[:20]}.json"
        midpoint = len(PAYLOAD) // 2
        part.write_bytes(PAYLOAD[:midpoint])
        metadata.write_text(
            json.dumps(
                {
                    "url_hash": fingerprint,
                    "filename": "resumed.pdf",
                    "etag": '"test-etag"',
                    "last_modified": "",
                    "total_bytes": len(PAYLOAD),
                }
            ),
            encoding="utf-8",
        )
        DownloadHandler.range_seen = False

        result = self._engine().download(Job(url, mode="file"))

        self.assertTrue(result.success)
        self.assertTrue(DownloadHandler.range_seen)
        self.assertEqual(result.output_path.name, "resumed.pdf")  # type: ignore[union-attr]
        self.assertEqual(result.output_path.read_bytes(), PAYLOAD)  # type: ignore[union-attr]
        self.assertFalse(part.exists())
        self.assertFalse(metadata.exists())

    def test_filename_safety_and_html_rules(self) -> None:
        self.assertEqual(safe_filename("../../CON.txt"), "_CON.txt")
        self.assertEqual(safe_filename("bad<name>.zip"), "bad_name_.zip")
        self.assertEqual(
            response_filename("", "https://example.com/path/archive.zip?token=x", ""),
            "archive.zip",
        )
        self.assertTrue(is_unexpected_html("text/html", "", "https://example.com/login"))
        self.assertFalse(
            is_unexpected_html("text/html", "attachment; filename=page.html", "https://x")
        )

    def test_registry_avoids_case_insensitive_collisions(self) -> None:
        registry = FilenameRegistry(self.directory)

        first = registry.reserve("File.zip")
        second = registry.reserve("file.zip")

        self.assertEqual(first.name, "File.zip")
        self.assertEqual(second.name, "file (1).zip")

    def test_many_small_network_reads_do_not_flood_progress_updates(self) -> None:
        payload = b"x" * (1024 * 1024)

        class TinyChunkResponse:
            def __init__(self) -> None:
                self.offset = 0

            def read1(self, _size: int) -> bytes:
                chunk = payload[self.offset : self.offset + 1024]
                self.offset += len(chunk)
                return chunk

        events: list[dict[str, object]] = []
        output = self.directory / "tiny-chunks.bin"
        part = self.directory / ".tiny-chunks.part"

        with patch("videodownloader.engine.http_file.time.monotonic", return_value=100.0):
            result = self._engine()._stream_response(
                TinyChunkResponse(),
                part,
                output,
                append=False,
                initial_size=0,
                total_bytes=len(payload),
                on_progress=events.append,
                attempt=1,
                max_attempts=1,
            )

        self.assertTrue(result.success)
        self.assertEqual(output.stat().st_size, len(payload))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["percent"], 100.0)

    def test_file_batch_downloads_concurrently_and_resumes_history(self) -> None:
        settings = FileDownloadConfig(
            save_dir=self.directory,
            history_file=self.directory / "history.jsonl",
            concurrency=2,
            retries=0,
            connect_timeout_seconds=3,
            read_timeout_seconds=3,
        )
        urls = (f"{self.base_url}/file", f"{self.base_url}/redirect")
        events: list[BatchItemEvent] = []
        service = FileBatchService(settings, FileHistoryStore(settings.history_file))

        summary = service.run(urls, on_item_finished=events.append)

        self.assertEqual(summary.succeeded, 2)
        self.assertEqual(
            [event.status for event in sorted(events, key=lambda event: event.index)],
            [BatchItemStatus.SUCCEEDED, BatchItemStatus.SUCCEEDED],
        )
        outputs = sorted(path.name for path in self.directory.glob("*.pdf"))
        self.assertEqual(outputs, ["report-한글 (1).pdf", "report-한글.pdf"])

        resumed_events: list[BatchItemEvent] = []
        resumed = FileBatchService(settings, FileHistoryStore(settings.history_file)).run(
            urls, on_item_finished=resumed_events.append
        )

        self.assertEqual(resumed.skipped, 2)
        self.assertTrue(all(event.result.output_path.is_file() for event in resumed_events))
        repeated = FileBatchService(settings, FileHistoryStore(settings.history_file)).run(
            urls, force_urls=frozenset({urls[1]})
        )
        self.assertEqual((repeated.skipped, repeated.succeeded), (1, 1))
        FileHistoryStore(settings.history_file).clear()
        self.assertFalse(settings.history_file.exists())
        self.assertEqual(len(list(self.directory.glob("*.pdf"))), 3)
        self.assertEqual(
            [event.status for event in resumed_events],
            [BatchItemStatus.SKIPPED, BatchItemStatus.SKIPPED],
        )

    def test_stalled_response_reports_wait_and_retries_from_partial_file(self) -> None:
        DownloadHandler.stall_requests = 0
        settings = FileDownloadConfig(
            save_dir=self.directory,
            retries=1,
            connect_timeout_seconds=3,
            read_timeout_seconds=1,
        )
        progress: list[dict[str, object]] = []
        engine = HttpFileEngine(
            settings,
            FilenameRegistry(self.directory),
            SpaceReservation(self.directory),
        )

        result = engine.download(
            Job(f"{self.base_url}/stall-once", mode="file"),
            on_progress=progress.append,
        )

        self.assertTrue(result.success)
        self.assertGreaterEqual(DownloadHandler.stall_requests, 2)
        phases = [event.get("phase") for event in progress]
        self.assertIn("waiting", phases)
        self.assertIn("retrying", phases)
        self.assertEqual(
            [event.get("attempt") for event in progress if event.get("phase") == "connecting"],
            [1, 2],
        )

    def test_hosts_share_slots_and_item_stop_keeps_queue_running(self) -> None:
        settings = FileDownloadConfig(save_dir=self.directory, concurrency=2)
        service = FileBatchService(settings, FileHistoryStore(self.directory / "history"))
        started = []
        stop = threading.Event()

        def download(engine, job, **kwargs):
            if job.url.endswith("/first"):
                stop.wait(3)
                return DownloadResult(False, error_kind=ErrorKind.CANCELLED)
            return DownloadResult(True)

        def on_start(index, total, url):
            started.append(index)
            if index == 3:
                self.assertTrue(service.control_item(1, reconnect=False))
                stop.set()

        with patch.object(HttpFileEngine, "download", download):
            summary = service.run(
                ("https://a.test/first", "https://A.test./second", "https://b.test/third"),
                on_item_start=on_start,
            )
        self.assertEqual(started, [1, 3, 2])
        self.assertFalse(summary.cancelled)
        self.assertEqual((summary.succeeded, summary.cancelled_items), (2, 1))

    def test_reconnect_resumes_one_file_without_duplicate_history(self) -> None:
        url = f"{self.base_url}/range"
        history = self.directory / "history"
        service = FileBatchService(self.settings, FileHistoryStore(history))
        phases = []

        def progress(event):
            phases.append(event["phase"])
            if event["phase"] == "downloading" and "reconnecting" not in phases:
                self.assertTrue(service.control_item(1, reconnect=True))

        with (
            patch("videodownloader.engine.http_file.CHUNK_SIZE", 1024),
            patch("videodownloader.engine.http_file.PROGRESS_EMIT_INTERVAL_SECONDS", 0),
        ):
            summary = service.run((url,), on_progress=progress)
        self.assertEqual(phases.count("reconnecting"), 1)
        self.assertEqual(summary.succeeded, 1)
        self.assertEqual(summary.cancelled_items, 0)
        self.assertEqual((self.directory / "report-한글.pdf").read_bytes(), PAYLOAD)
        self.assertEqual(len(history.read_bytes().splitlines()), 1)

    def test_history_checks_only_requested_files(self) -> None:
        path = self.directory / "history"
        path.write_bytes(
            b"\xff\n"
            + json.dumps({"url_hash": "other", "output_path": "unrelated.bin", "size": 1}).encode()
        )
        store = FileHistoryStore(path)
        with patch.object(Path, "stat", autospec=True, side_effect=Path.stat) as stat:
            self.assertEqual(store.completed_paths({"wanted"}), {})
        self.assertEqual([call.args[0] for call in stat.call_args_list], [path])

    def test_file_batch_cancel_leaves_queued_items_unprocessed(self) -> None:
        started = threading.Event()

        class BlockingEngine:
            def __init__(self, *_args: object, **_kwargs: object) -> None:
                self.cancelled = threading.Event()

            def cancel(self) -> None:
                self.cancelled.set()

            def download(self, _job: Job, *, on_progress: object = None) -> DownloadResult:
                started.set()
                self.cancelled.wait(2)
                return DownloadResult(
                    False,
                    error_kind=ErrorKind.CANCELLED,
                    message="cancelled",
                )

        settings = FileDownloadConfig(
            save_dir=self.directory,
            history_file=self.directory / "history.jsonl",
            concurrency=1,
            retries=0,
        )
        service = FileBatchService(settings, FileHistoryStore(settings.history_file))
        summaries: list[BatchSummary] = []

        with patch("videodownloader.service.file_batch.HttpFileEngine", BlockingEngine):
            thread = threading.Thread(
                target=lambda: summaries.append(
                    service.run(
                        (
                            "https://example.com/one",
                            "https://example.com/two",
                            "https://example.com/three",
                        )
                    )
                )
            )
            thread.start()
            self.assertTrue(started.wait(1))
            service.cancel()
            thread.join(timeout=3)

        self.assertFalse(thread.is_alive())
        summary = summaries[0]
        self.assertTrue(summary.cancelled)
        self.assertEqual(summary.cancelled_items, 1)
        self.assertEqual(summary.unprocessed, 2)


if __name__ == "__main__":
    unittest.main()
