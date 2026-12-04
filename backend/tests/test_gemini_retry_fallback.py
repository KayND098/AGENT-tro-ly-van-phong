"""
backend/tests/test_gemini_retry_fallback.py
Kiểm thử cơ chế Retry (exponential backoff) & Mô hình dự phòng (Fallback Model) cho GeminiLLM.
Mock 100%, không gọi mạng thật, mock time.sleep để chạy tức thì.
"""
import logging
import os
import unittest
from unittest.mock import MagicMock, patch

from app.agent.llm import GeminiLLM


class TestGeminiRetryFallback(unittest.TestCase):
    def setUp(self):
        self.secret_key = "AIzaSy_SECRET_TEST_KEY_DO_NOT_LEAK_999"

    def _make_success_response(self, text="OK", function_calls=None):
        resp = MagicMock()
        resp.text = text
        resp.function_calls = function_calls or []
        candidate = MagicMock()
        candidate.content = MagicMock()
        resp.candidates = [candidate]
        return resp

    def test_1_retry_on_503_succeeds_on_second_attempt(self):
        """Mô hình chính gặp 503 ở lần 1, thành công ở lần retry thứ 2 -> trả kết quả bình thường."""
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [
            Exception("503 Service Unavailable"),
            self._make_success_response("Xin chào từ lần retry!"),
        ]

        llm = GeminiLLM(
            api_key=self.secret_key,
            model="gemini-3.8-flash",
            fallback_model="gemini-2.5-flash",
            max_retries=2,
            retry_base_delay=1.0,
            client=mock_client,
        )

        with patch("time.sleep") as mock_sleep:
            res = llm.generate_response(
                messages=[{"role": "user", "content": "Xin chào"}],
                available_tools=[],
            )

        self.assertEqual(res["content"], "Xin chào từ lần retry!")
        self.assertEqual(mock_client.models.generate_content.call_count, 2)
        self.assertEqual(mock_sleep.call_count, 1)
        # Chỉ dùng model chính
        for c in mock_client.models.generate_content.call_args_list:
            self.assertEqual(c.kwargs["model"], "gemini-3.8-flash")

    def test_2_429_exhausts_retries_then_switches_to_fallback_model(self):
        """Mô hình chính gặp 429 liên tiếp vượt quá GEMINI_MAX_RETRIES -> chuyển sang GEMINI_FALLBACK_MODEL."""
        mock_client = MagicMock()
        # 1 lần đầu + 2 lần retry = 3 lần trên model chính đều 429, sau đó fallback thành công
        mock_client.models.generate_content.side_effect = [
            Exception("429 Too Many Requests"),
            Exception("429 Resource Exhausted"),
            Exception("429 Quota exceeded"),
            self._make_success_response("Phản hồi từ mô hình dự phòng!"),
        ]

        llm = GeminiLLM(
            api_key=self.secret_key,
            model="gemini-3.8-flash",
            fallback_model="gemini-2.5-flash",
            max_retries=2,
            retry_base_delay=0.5,
            client=mock_client,
        )

        with patch("time.sleep") as mock_sleep, self.assertLogs(level="WARNING") as cm:
            res = llm.generate_response(
                messages=[{"role": "user", "content": "Tóm tắt giúp tôi"}],
                available_tools=[],
            )

        self.assertEqual(res["content"], "Phản hồi từ mô hình dự phòng!")
        self.assertEqual(mock_client.models.generate_content.call_count, 4)
        self.assertEqual(mock_sleep.call_count, 2)
        models_called = [c.kwargs["model"] for c in mock_client.models.generate_content.call_args_list]
        self.assertEqual(
            models_called,
            ["gemini-3.8-flash", "gemini-3.8-flash", "gemini-3.8-flash", "gemini-2.5-flash"],
        )
        self.assertTrue(any("gemini-2.5-flash" in log for log in cm.output))

    def test_3_404_skips_retry_and_falls_back_immediately(self):
        """Mô hình chính trả 404 (not found) -> chuyển ngay sang GEMINI_FALLBACK_MODEL không lãng phí retry."""
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [
            Exception("404 Model gemini-3.8-flash not found"),
            self._make_success_response("Thành công trên fallback ngay lập tức!"),
        ]

        llm = GeminiLLM(
            api_key=self.secret_key,
            model="gemini-3.8-flash",
            fallback_model="gemini-2.5-flash",
            max_retries=2,
            retry_base_delay=1.0,
            client=mock_client,
        )

        with patch("time.sleep") as mock_sleep:
            res = llm.generate_response(
                messages=[{"role": "user", "content": "Kiểm tra 404"}],
                available_tools=[],
            )

        self.assertEqual(res["content"], "Thành công trên fallback ngay lập tức!")
        self.assertEqual(mock_client.models.generate_content.call_count, 2)
        mock_sleep.assert_not_called()
        models_called = [c.kwargs["model"] for c in mock_client.models.generate_content.call_args_list]
        self.assertEqual(models_called, ["gemini-3.8-flash", "gemini-2.5-flash"])

    def test_4_401_or_403_stops_immediately_no_retry_no_fallback_no_key_leak(self):
        """Lỗi 401/403 -> dừng ngay, không retry, không gọi fallback, không lộ API key."""
        for status_err in (
            f"401 Unauthorized: invalid API key {self.secret_key}",
            f"403 PermissionDenied for key {self.secret_key}",
        ):
            mock_client = MagicMock()
            mock_client.models.generate_content.side_effect = Exception(status_err)

            llm = GeminiLLM(
                api_key=self.secret_key,
                model="gemini-3.8-flash",
                fallback_model="gemini-2.5-flash",
                max_retries=2,
                retry_base_delay=1.0,
                client=mock_client,
            )

            with patch("time.sleep") as mock_sleep, self.assertLogs(level="ERROR") as cm:
                res = llm.generate_response(
                    messages=[{"role": "user", "content": "Xin chào"}],
                    available_tools=[],
                )

            self.assertEqual(mock_client.models.generate_content.call_count, 1)
            mock_sleep.assert_not_called()
            self.assertEqual(res["tool_calls"], [])
            self.assertNotIn(self.secret_key, res["content"])
            for log_line in cm.output:
                self.assertNotIn(self.secret_key, log_line)

    def test_5_both_primary_and_fallback_503_returns_friendly_message(self):
        """Cả mô hình chính và dự phòng đều gặp 503 -> trả thông báo thân thiện, không crash."""
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = Exception(
            f"503 Service Unavailable (key={self.secret_key})"
        )

        llm = GeminiLLM(
            api_key=self.secret_key,
            model="gemini-3.8-flash",
            fallback_model="gemini-2.5-flash",
            max_retries=1,
            retry_base_delay=0.5,
            client=mock_client,
        )

        with patch("time.sleep") as mock_sleep, self.assertLogs(level="ERROR") as cm:
            res = llm.generate_response(
                messages=[{"role": "user", "content": "Xin chào"}],
                available_tools=[],
            )

        # 2 lần trên primary (1 + 1 retry) + 2 lần trên fallback (1 + 1 retry) = 4 lần
        self.assertEqual(mock_client.models.generate_content.call_count, 4)
        self.assertEqual(mock_sleep.call_count, 2)
        self.assertEqual(res["tool_calls"], [])
        self.assertIn("quá tải", res["content"].lower())
        self.assertNotIn(self.secret_key, res["content"])
        for log_line in cm.output:
            self.assertNotIn(self.secret_key, log_line)

    def test_6_function_calling_on_fallback_receives_tools_and_contents(self):
        """Kịch bản Function Calling: mô hình dự phòng nhận đúng tools, contents và disable automatic_function_calling."""
        fc = MagicMock()
        fc.name = "search_email"
        fc.args = {"query": "Minh"}

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [
            Exception("503 Overloaded"),
            Exception("503 Overloaded"),
            self._make_success_response(text="", function_calls=[fc]),
        ]

        llm = GeminiLLM(
            api_key=self.secret_key,
            model="gemini-3.8-flash",
            fallback_model="gemini-2.5-flash",
            max_retries=1,
            retry_base_delay=0.2,
            client=mock_client,
        )

        tools = [
            {
                "name": "search_email",
                "description": "Tìm email",
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            }
        ]
        history = [
            {"role": "user", "content": "Tìm email của Minh"},
        ]

        with patch("time.sleep"):
            res = llm.generate_response(messages=history, available_tools=tools)

        self.assertEqual(len(res["tool_calls"]), 1)
        self.assertEqual(res["tool_calls"][0]["name"], "search_email")
        self.assertEqual(res["tool_calls"][0]["args"], {"query": "Minh"})

        # Kiểm tra lời gọi tới fallback model có đầy đủ tools, contents và disable automatic_function_calling
        fallback_call = mock_client.models.generate_content.call_args_list[-1]
        self.assertEqual(fallback_call.kwargs["model"], "gemini-2.5-flash")
        self.assertTrue(len(fallback_call.kwargs["contents"]) == 1)
        cfg = fallback_call.kwargs["config"]
        self.assertIsNotNone(cfg.tools)
        self.assertTrue(cfg.automatic_function_calling.disable)

    def test_7_env_configuration_and_invalid_env_values_fallback_to_defaults(self):
        """Đọc GEMINI_FALLBACK_MODEL, GEMINI_MAX_RETRIES, GEMINI_RETRY_BASE_DELAY từ env; giá trị lỗi -> mặc định."""
        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": self.secret_key,
                "GEMINI_MODEL": "gemini-3.8-flash",
                "GEMINI_FALLBACK_MODEL": "gemini-2.5-flash",
                "GEMINI_MAX_RETRIES": "abc",
                "GEMINI_RETRY_BASE_DELAY": "not_a_float",
            },
            clear=False,
        ):
            llm = GeminiLLM(client=MagicMock())
            self.assertEqual(llm.model, "gemini-3.8-flash")
            self.assertEqual(llm.fallback_model, "gemini-2.5-flash")
            self.assertEqual(llm.max_retries, 2)
            self.assertEqual(llm.retry_base_delay, 1.0)
