"""Offline tests for RapidOCR payload parsing and source-name matching."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request

_ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "tcl_tv"
_SPEC = importlib.util.spec_from_file_location("tcl_tv_ocr", _ROOT / "ocr.py")
assert _SPEC is not None and _SPEC.loader is not None
ocr = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = ocr
_SPEC.loader.exec_module(ocr)


class OcrTests(unittest.TestCase):
    def test_normalize_url_appends_ocr_path(self) -> None:
        self.assertIsNone(ocr.normalize_ocr_url(""))
        self.assertIsNone(ocr.normalize_ocr_url(None))
        self.assertEqual(
            ocr.normalize_ocr_url("http://192.168.1.10:9003"),
            "http://192.168.1.10:9003/ocr",
        )
        self.assertEqual(
            ocr.normalize_ocr_url(" http://192.168.1.10:9003/ocr "),
            "http://192.168.1.10:9003/ocr",
        )
        with self.assertRaises(ValueError):
            ocr.normalize_ocr_url("not-a-url")

    def test_texts_from_rapidocr_dict(self) -> None:
        payload = {
            "0": {"rec_txt": "HDMI 1", "score": 0.91},
            "1": {"rec_txt": "  14:32  ", "score": "0.8"},
        }
        self.assertEqual(ocr.texts_from_payload(payload), ["HDMI 1", "14:32"])
        self.assertEqual(ocr.texts_from_payload({}), [])
        self.assertEqual(
            ocr.texts_from_payload(
                {"data": [[[0, 0], "AV", 0.9], [[1, 1], "HDMI2", 0.8]]}
            ),
            ["AV", "HDMI2"],
        )

    def test_match_prefers_longer_hdmi_name(self) -> None:
        names = ["HDMI 1", "HDMI 11", "AV"]
        self.assertEqual(ocr.match_source(names, ["HDMI1"]), "HDMI 1")
        self.assertEqual(ocr.match_source(names, ["HDMI 11"]), "HDMI 11")
        self.assertEqual(ocr.match_source(names, ["输入源 HDMI2"]), None)
        self.assertEqual(ocr.match_source(["HDMI 2", *names], ["输入源 HDMI2"]), "HDMI 2")
        self.assertEqual(ocr.match_source(names, ["av"]), "AV")
        self.assertIsNone(ocr.match_source(names, ["14:32", "TCL"]))

    def test_match_hdmi3_no_signal_osd(self) -> None:
        names = ["HDMI 1", "HDMI 2", "HDMI 3", "AV"]
        texts = [
            "screenshot.jpg",
            "image",
            "ocr",
            "HDMI3暂无发现信号源",
            "请检查外部设备是否已启动电源；请检查连接线缆是否完全插入端口",
            "可尝试切换信号源或使用【HDMI诊断】进一步检测",
            "切换信号源",
            "HDMI诊断",
            "HDMI3暂无发现信号源\n请检查外部设备是否已启动电源；请检查连接线缆是否完全插入端口\n可尝试切换信号源或使用【HDMI诊断】进一步检测\n切换信号源\nHDMI诊断",
        ]
        self.assertEqual(ocr.match_source(names, texts), "HDMI 3")

    def test_match_custom_keyword_not_source_name(self) -> None:
        texts = ["HDMI3暂无发现信号源", "切换信号源"]
        self.assertEqual(
            ocr.match_source_labels(
                [("机顶盒", ["HDMI3", "暂无发现信号源"], True)], texts
            ),
            "机顶盒",
        )
        self.assertIsNone(ocr.match_source(["机顶盒"], texts))
        cleaned = ocr.clean_ocr_texts(texts)
        self.assertNotIn("screenshot.jpg", cleaned)
        self.assertNotIn("image", cleaned)
        self.assertNotIn("ocr", cleaned)
        self.assertEqual(cleaned[0], "HDMI3暂无发现信号源")

    def test_texts_from_payload_skips_upload_metadata(self) -> None:
        payload = {
            "filename": "screenshot.jpg",
            "content_type": "image/jpeg",
            "0": {"rec_txt": "HDMI3暂无发现信号源", "score": 0.9},
            "1": {"rec_txt": "HDMI诊断", "score": 0.8},
        }
        self.assertEqual(
            ocr.texts_from_payload(payload),
            ["HDMI3暂无发现信号源", "HDMI诊断"],
        )

    def test_saved_ocr_options_omits_when_empty(self) -> None:
        self.assertEqual(ocr.saved_ocr_options({}), {})
        self.assertEqual(
            ocr.saved_ocr_options({"ocr_url": "http://127.0.0.1:9003"}),
            {
                "ocr_url": "http://127.0.0.1:9003/ocr",
                "ocr_delay": ocr.DEFAULT_OCR_DELAY,
                "ocr_power_on_delay": ocr.DEFAULT_OCR_POWER_ON_DELAY,
            },
        )

    def test_recognize_image_posts_multipart(self) -> None:
        captured: dict[str, Request] = {}

        class _Resp:
            def read(self) -> bytes:
                return json.dumps({"0": {"rec_txt": "HDMI 1", "score": 0.9}}).encode()

            def __enter__(self) -> _Resp:
                return self

            def __exit__(self, *args: object) -> None:
                return None

        def fake_urlopen(request: Request, timeout: float = 0) -> _Resp:
            captured["req"] = request
            return _Resp()

        original = ocr.urlopen
        ocr.urlopen = fake_urlopen  # type: ignore[method-assign]
        try:
            texts = ocr.recognize_image(
                "http://127.0.0.1:9003/ocr", b"\x89PNG\r\n\x1a\nxxxx"
            )
        finally:
            ocr.urlopen = original  # type: ignore[method-assign]
        self.assertEqual(texts, ["HDMI 1"])
        request = captured["req"]
        self.assertEqual(request.full_url, "http://127.0.0.1:9003/ocr")
        data = request.data or b""
        self.assertIn(b'name="file"', data)
        self.assertNotIn(b'name="image_file"', data)
        self.assertIn(b"screenshot.png", data)

    def test_missing_body_fields_fastapi_file(self) -> None:
        self.assertEqual(
            ocr.missing_body_fields(
                '{"detail":[{"type":"missing","loc":["body","file"],'
                '"msg":"Field required","input":null}]}'
            ),
            ["file"],
        )

    def test_recognize_image_retries_missing_field(self) -> None:
        calls: list[Request] = []

        class _Resp:
            def read(self) -> bytes:
                return json.dumps({"0": {"rec_txt": "AV", "score": 0.9}}).encode()

            def __enter__(self) -> _Resp:
                return self

            def __exit__(self, *args: object) -> None:
                return None

        def fake_urlopen(request: Request, timeout: float = 0) -> _Resp:
            calls.append(request)
            data = request.data or b""
            if b'name="upload"' not in data:
                raise HTTPError(
                    request.full_url,
                    422,
                    "Unprocessable Entity",
                    None,
                    io.BytesIO(
                        b'{"detail":[{"type":"missing","loc":["body","upload"],'
                        b'"msg":"Field required","input":null}]}'
                    ),
                )
            return _Resp()

        original = ocr.urlopen
        ocr.urlopen = fake_urlopen  # type: ignore[method-assign]
        try:
            texts = ocr.recognize_image(
                "http://127.0.0.1:9003/ocr", b"\x89PNG\r\n\x1a\nxxxx"
            )
        finally:
            ocr.urlopen = original  # type: ignore[method-assign]
        self.assertEqual(texts, ["AV"])
        self.assertEqual(len(calls), 2)
        self.assertIn(b'name="upload"', calls[1].data or b"")

    def test_recognize_image_http_error(self) -> None:
        def fake_urlopen(request: Request, timeout: float = 0) -> object:
            raise HTTPError(
                request.full_url, 500, "boom", None, io.BytesIO(b"nope")
            )

        original = ocr.urlopen
        ocr.urlopen = fake_urlopen  # type: ignore[method-assign]
        try:
            with self.assertRaises(ocr.OcrError):
                ocr.recognize_image("http://127.0.0.1:9003/ocr", b"\xff\xd8xxxx")
        finally:
            ocr.urlopen = original  # type: ignore[method-assign]
