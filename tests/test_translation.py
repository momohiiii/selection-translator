"""Exercise the request and stream contract with a fake HTTP transport."""

import io
import json
import threading
import unittest
import urllib.error
from unittest.mock import Mock, patch

import deepseek_service as service


def stream(*events):
    return io.BytesIO(
        b"".join(b"data: " + json.dumps(event, ensure_ascii=False).encode("utf-8") + b"\n\n"
                 if not isinstance(event, bytes) else event + b"\n\n" for event in events)
    )


def choice(content=None, reason=None):
    return {"choices": [{"delta": {"content": content}, "finish_reason": reason}]}


class TranslationTests(unittest.TestCase):
    def setUp(self):
        self.cancelled = threading.Event()
        self.open = Mock()
        install = patch.object(service.urllib.request, "build_opener", return_value=Mock(open=self.open))
        install.start()
        self.addCleanup(install.stop)

    def translation(self, target="简体中文", source="Open the window."):
        return service.translate("fake-test-key", target, source, self.cancelled)

    def test_stream_returns_unicode_fragments_in_order(self):
        self.open.return_value = stream(
            b": heartbeat", choice(), choice("打开"), {"choices": []}, choice("窗户。", "stop"), b"data: [DONE]",
        )
        self.assertEqual(list(self.translation()), ["打开", "窗户。"])
        request = self.open.call_args.args[0]
        body = json.loads(request.data)
        self.assertEqual(request.full_url, "https://api.deepseek.com/chat/completions")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer fake-test-key")
        self.assertEqual(body["model"], "deepseek-flash")
        self.assertTrue(body["stream"])
        self.assertEqual(body["thinking"], {"type": "disabled"})
        self.assertEqual(body["messages"][-1], {"role": "user", "content": "Open the window."})

    def test_explicit_destination_is_in_system_message_and_preserves_source(self):
        self.open.return_value = stream(choice("English"), b"data: [DONE]")
        source = "第一行\nhttps://example.com"
        self.assertEqual(list(self.translation("English", source)), ["English"])
        messages = json.loads(self.open.call_args.args[0].data)["messages"]
        self.assertIn("English", messages[0]["content"])
        self.assertEqual(messages[1]["content"], source)

    def test_auto_single_english_word_requests_a_chinese_definition(self):
        self.open.return_value = stream(choice("火车\n训练"), b"data: [DONE]")
        list(self.translation(next(iter(service.TARGETS)), "train"))
        messages = json.loads(self.open.call_args.args[0].data)["messages"]
        self.assertIn("Translate to Simplified Chinese.", messages[0]["content"])
        self.assertIn("single word", messages[0]["content"])
        self.assertIn("distinct common meanings", messages[0]["content"])

    def test_auto_english_sentence_requires_spelled_out_numbers_to_be_translated(self):
        self.open.return_value = stream(choice("火车周一九点出发。"), b"data: [DONE]")
        list(self.translation(service.AUTOMATIC_DIRECTION, "The train leaves at nine on Monday."))
        instruction = json.loads(self.open.call_args.args[0].data)["messages"][0]["content"]
        self.assertIn("Translate to Simplified Chinese.", instruction)
        self.assertIn("spelled-out numbers", instruction)
        self.assertIn("时间用中文或阿拉伯数字表达", instruction)

    def test_automatic_direction_keeps_model_detection_for_han_text(self):
        self.assertEqual(service.resolve_target(service.AUTOMATIC_DIRECTION, "繁體中文！"), service.AUTOMATIC_DIRECTION)
        self.assertEqual(service.resolve_target(service.AUTOMATIC_DIRECTION, "C’était demain."), "简体中文")
        self.assertEqual(service.resolve_target("日本語", "English."), "日本語")

    def test_cancel_before_start_makes_no_request(self):
        self.cancelled.set()
        self.assertEqual(list(self.translation()), [])
        self.open.assert_not_called()

    def test_cancel_after_first_fragment_closes_response(self):
        response = self.open.return_value = stream(choice("打开"), choice("窗户。"), b"data: [DONE]")
        job = self.translation()
        self.assertEqual(next(job), "打开")
        self.cancelled.set()
        self.assertEqual(list(job), [])
        self.assertTrue(response.closed)

    def test_http_errors_have_actionable_messages(self):
        for code, meaning in ((401, "API Key"), (402, "余额"), (429, "频繁"), (503, "HTTP 503")):
            with self.subTest(code=code):
                failure_body = io.BytesIO(b"response body")
                self.open.side_effect = urllib.error.HTTPError(service.ENDPOINT, code, "", {}, failure_body)
                with self.assertRaisesRegex(service.TranslationError, meaning):
                    list(self.translation())
                self.assertTrue(failure_body.closed)

    def test_timeout_and_connection_error_are_distinct(self):
        for reason, meaning in ((TimeoutError(), "超时"), (OSError(), "无法连接")):
            with self.subTest(reason=type(reason).__name__):
                self.open.side_effect = urllib.error.URLError(reason)
                with self.assertRaisesRegex(service.TranslationError, meaning):
                    list(self.translation())

    def test_invalid_and_incomplete_streams_have_distinct_errors(self):
        cases = (
            ([b"data: [DONE]"], "没有返回译文"),
            ([b"data: {malformed json}"], "无法读取"),
            ([choice("partial")], "中断"),
            ([choice(reason="length")], "长度上限"),
            ([choice(reason="content_filter")], "停止"),
        )
        for events, meaning in cases:
            with self.subTest(meaning=meaning):
                self.open.return_value = stream(*events)
                with self.assertRaisesRegex(service.TranslationError, meaning):
                    list(self.translation())

    def test_redirect_does_not_forward_the_authenticated_request(self):
        request = urllib.request.Request(service.ENDPOINT, headers={"Authorization": "Bearer fake-test-key"})
        self.assertIsNone(service.NoRedirect().redirect_request(request, None, 307, "", {}, "https://example.com"))


if __name__ == "__main__":
    unittest.main()
