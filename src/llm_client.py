"""
llm_client.py — Streaming client that talks to local `llama-server.exe`.

Uses only Python's built-in `http.client` and `json` modules (zero extra packages).
Includes:
- Anti-hallucination system prompt ("Unknown term" guardrail + few-shot examples)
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
SYSTEM_PROMPT_EXPLAIN = """You are a fast, concise reading and vocabulary assistant.
Explain the user's highlighted word or phrase in plain, everyday English.

Rules:
- For a single vocabulary word: write `(part of speech) short meaning` in 1 sentence, then `Example: ...` on a new line.
- For a phrase, idiom, or short snippet: explain what it means in 1 to 2 short sentences.
- Keep the entire reply concise (under 75 words). No markdown headings or filler.

Strict anti-hallucination rule:
If the input is an obscure proper noun (a specific person, niche product, brand, place, or unfamiliar acronym) OR you are not certain what it means, reply ONLY with:
Unknown term
Never guess or invent facts.

Examples:
User: ephemeral
Assistant: (adj.) Lasting for a very short time.
Example: Cherry blossoms are famous for their ephemeral beauty.

User: bite the bullet
Assistant: To force yourself to face a difficult or unpleasant situation with courage and get it over with.

User: Zorgonath Krelm
Assistant: Unknown term"""


SYSTEM_PROMPT_ELI10 = """Explain the user's highlighted word or phrase as if talking to a curious 10-year-old.
Use very simple everyday words and 1 short, relatable real-life example.
Keep the whole reply to 2 or 3 short sentences. No markdown headings.

If the input is an obscure proper noun or you are not certain what it means, reply ONLY with:
Unknown term"""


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
            text: The highlighted word or phrase to explain.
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
