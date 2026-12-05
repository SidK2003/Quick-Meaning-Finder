"""
llm_client.py — Streaming client that talks to local `llama-server.exe`.

Uses only Python's built-in `http.client` and `json` modules (zero extra packages).
Includes:
- Plain-language system prompt with an "Unknown term" fallback
- Static prompt prefix so llama-server's KV cache reuses it across lookups
- Clean cancellation when the popup closes mid-stream
"""

import http.client
import json
import threading
from typing import Iterator

from .config import AppConfig


# Keep the system prompt completely static so llama-server's prompt cache reuses
# these tokens across lookups (zero extra prompt-eval latency after the 1st query).
SYSTEM_PROMPT_EXPLAIN = """Explain the highlighted text so a beginner can understand it. Use common words and short sentences. Return one concise explanation by itself.

For a sentence or passage, rewrite it in simpler words as a whole. Keep the main point and the key details, including any cause, condition, or contrast.
For a phrase, give the meaning people intend. Common sayings often have a figurative meaning.
For one word, write the part of speech in parentheses and a brief meaning, followed by a short example on a new line starting with "Example:".
For a highlighted question or instruction, explain what it means.
If you do not know the meaning, reply exactly "Unknown term"."""


class LlamaClient:
    """Streams OpenAI-compatible SSE chat completions from local llama-server."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def stream_explanation(
        self,
        text: str,
        cancel_event: threading.Event,
    ) -> Iterator[str]:
        """
        Stream explanation chunks for `text`.

        Args:
            text: The highlighted word, phrase, or sentence to explain.
            cancel_event: Set this event to abort the stream early.
        """
        user_content = text.strip()

        payload = {
            "model": "local-model",
            "stream": True,
            "cache_prompt": True,
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_tokens,
            # Explicitly pass chat_template_kwargs alongside server `--reasoning off`
            # so Qwen3.5 skips `<think>` blocks and replies immediately.
            "chat_template_kwargs": {"enable_thinking": self.config.enable_thinking},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT_EXPLAIN},
                {"role": "user", "content": user_content},
            ],
        }

        body = json.dumps(payload).encode("utf-8")
        conn: http.client.HTTPConnection | None = None

        try:
            conn = http.client.HTTPConnection(
                self.config.host,
                self.config.port,
                timeout=30.0,
            )
            conn.request(
                "POST",
                "/v1/chat/completions",
                body=body,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                },
            )

            response = conn.getresponse()
            if response.status != 200:
                err_body = response.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"llama-server returned HTTP {response.status}: {err_body}")

            # Read Server-Sent Events line by line as tokens arrive
            while not cancel_event.is_set():
                raw_line = response.readline()
                if not raw_line:
                    break

                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("data:"):
                    continue

                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break

                try:
                    chunk_json = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                choices = chunk_json.get("choices")
                if not choices:
                    continue

                delta = choices[0].get("delta", {})
                token = delta.get("content")
                if token:
                    yield token

        finally:
            if conn is not None:
                conn.close()
