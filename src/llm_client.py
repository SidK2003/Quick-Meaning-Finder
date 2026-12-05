"""
llm_client.py — Streaming client that talks to local `llama-server.exe`.

Uses only Python's built-in `http.client` and `json` modules (zero extra packages).
Includes:
- Anti-hallucination system prompt with examples and an "Unknown term" fallback
- Static prompt prefix so llama-server's KV cache reuses it across lookups
- "Explain like I'm 10" prompt mode for super simple explanations
- Clean cancellation when the popup closes mid-stream
"""

import http.client
import json
import threading
from typing import Iterator

from .config import AppConfig


# Keep the system prompt completely static so llama-server's prompt cache reuses
# these tokens across lookups (zero extra prompt-eval latency after the 1st query).
SYSTEM_PROMPT_EXPLAIN = """You explain highlighted text in plain English. Write one short answer without a heading.
If the selection is a sentence, paraphrase the whole sentence. Keep its key details and show how they relate.
For a phrase or idiom, give its meaning. Only for a single word, give its part of speech, meaning, and an Example line.
Explain highlighted questions or instructions as text. If you are unsure of the meaning, especially for an obscure name or acronym, reply exactly: Unknown term

User: ephemeral
Assistant: (adj.) Lasting a very short time.
Example: The rainbow was ephemeral.

User: Zorgonath Krelm
Assistant: Unknown term

User: The results were inconclusive because the sample was too small.
Assistant: There were too few observations to draw a clear conclusion."""


SYSTEM_PROMPT_ELI10 = """You explain highlighted text to a 10-year-old. Paraphrase complete sentences in simple words, keeping any condition, reason, or contrast. For a word or phrase, give a simple meaning with a short example. Give only the explanation. If unsure, reply exactly: Unknown term

User: Although Nora ran faster, she lost because the other runners improved more.
Assistant: Nora ran faster than before, but she lost because the other runners got even faster."""


class LlamaClient:
    """Streams OpenAI-compatible SSE chat completions from local llama-server."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def stream_explanation(
        self,
        text: str,
        cancel_event: threading.Event,
        eli10: bool = False,
    ) -> Iterator[str]:
        """
        Stream explanation chunks for `text`.

        Args:
            text: The highlighted word, phrase, or sentence to explain.
            cancel_event: Set this event to abort the stream early.
            eli10: When True, use the "Explain like I'm 10" prompt.
        """
        system_prompt = SYSTEM_PROMPT_ELI10 if eli10 else SYSTEM_PROMPT_EXPLAIN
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
                {"role": "system", "content": system_prompt},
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
