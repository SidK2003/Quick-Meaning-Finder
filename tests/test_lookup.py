"""Exercise lookup, streaming and caching without starting the model or the tray."""

from contextlib import nullcontext
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import Mock, patch

from src.cache_db import DefinitionCache
from src.config import AppConfig
from src.llm_client import LlamaClient

if sys.platform == "win32":
    from src.main import QuickMeaningApp


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.cache = DefinitionCache(Path(":memory:"), prompt_key="prompt")
        self.addCleanup(self.cache.close)

    def test_case_matters_but_spacing_does_not(self):
        self.cache.put("I work in IT.", "model", "Computing")
        self.assertIsNone(self.cache.get("I work in it.", "model"))
        self.cache.put("I work in it.", "model", "Pronoun")
        self.assertEqual(self.cache.get(" I work  in\nIT. ", "model"), "Computing")
        self.assertEqual(self.cache.get("I work in it.", "model"), "Pronoun")

    def test_cache_hit_normalizes_only_the_incoming_selection(self):
        self.cache.put("I work in IT.", "model", "Computing")
        with patch.object(self.cache, "normalize_term", wraps=self.cache.normalize_term) as normalize:
            self.assertEqual(self.cache.get("I work in  IT.", "model"), "Computing")
            normalize.assert_called_once_with("I work in  IT.")


def stream(content, reason, end=b"data: [DONE]\n"):
    choice = {"delta": {"content": content}, "finish_reason": reason}
    data = json.dumps({"choices": [choice]}).encode()
    response = Mock(status=200)
    response.readline.side_effect = [b"data: " + data + b"\n", end, b""]
    return response


@unittest.skipUnless(sys.platform == "win32", "Windows lookup worker")
class LookupTests(unittest.TestCase):
    term = "I work in IT."

    def setUp(self):
        self.app = QuickMeaningApp.__new__(QuickMeaningApp)
        self.app.config = AppConfig()
        self.app._ai_action = Mock(return_value=None)
        self.app._model_lock = threading.Lock()
        self.app._generation_lock = threading.Lock()
        self.app.client = LlamaClient(self.app.config)
        self.app.client._count_prompt_tokens = Mock(return_value=200)
        self.app.server = Mock()
        self.app.server.use.return_value = nullcontext()
        self.app.cache = DefinitionCache(Path(":memory:"))
        self.addCleanup(self.app.cache.close)
        self.app._refresh_tray = Mock()
        self.app.popup = Mock()
        self.cancel = threading.Event()
        self.model = self.app.config.model_path.name
        http = patch("src.llm_client.http.client.HTTPConnection")
        self.conn = http.start().return_value
        self.addCleanup(http.stop)
        dictionary = patch("src.main.lookup_definition", return_value=None)
        dictionary.start()
        self.addCleanup(dictionary.stop)

    def lookup(self, *responses, **kwargs):
        self.conn.getresponse.side_effect = responses
        self.app._run_stream_worker(1, self.term, self.cancel, **kwargs)

    def cache_model(self):
        from src.llm_client import prompt_key
        return self.model + "|" + prompt_key(self.term, self.app.config.explanation_language)

    def budgets(self):
        return [json.loads(req.kwargs["body"])["max_tokens"] for req in self.conn.request.call_args_list]

    def test_old_app_status_cache_display(self):
        self.term = "Will QMF support Wikipedia?"
        old = "Quick Meaning Finder currently offers local explanations. Wikipedia lookup is unavailable."
        self.app.cache.put(self.term, self.cache_model(), old)
        self.lookup()
        self.app.popup.post_lookup_result.assert_called_once_with(
            1, old.replace("Quick Meaning Finder", "TxtSense"), "Cached AI", source="TxtSense")
        self.assertEqual(self.app.cache.get(self.term, self.cache_model()), old)
        self.app.server.ensure_running.assert_not_called()

    def test_disabled_ai_uses_dictionary_then_cache_and_shows_setup_on_miss(self):
        del self.app._ai_action
        self.app.config.ai_enabled = False
        with patch("src.main.lookup_definition", return_value="Dictionary answer"):
            self.lookup()
        self.app.popup.post_lookup_result.assert_called_with(1, "Dictionary answer", "Dictionary", source="Dictionary")
        self.lookup()
        self.app.popup.post_ai_miss.assert_called_once_with(1)
        self.app.cache.put(self.term, self.cache_model(), "Saved answer")
        self.lookup()
        self.assertEqual(self.app.popup.post_lookup_result.call_args.args[1], "Saved answer")
        self.app.server.use.assert_not_called()

    def test_language_separates_cache_and_bypasses_english_dictionary(self):
        with patch("src.main.lookup_definition", return_value="English") as dictionary:
            self.lookup(stream("Hola", "stop"), language="es")
            self.lookup(language="es")
            dictionary.assert_not_called()
            self.assertEqual(self.app.popup.post_lookup_result.call_args.args[1], "Hola")
            self.lookup(language="en")
            self.assertEqual(self.app.popup.post_lookup_result.call_args.args[1], "English")
            self.lookup(stream("Hallo", "stop"), language="de")
            self.assertEqual(self.app.cache.count(), 2)

    def test_dictionary_only_hint_is_persisted_once(self):
        self.app.config.ai_enabled = False
        with patch("src.main.update_user_config") as save:
            self.assertIn("Set up AI", self.app._ai_miss_message())
            self.assertEqual(self.app._ai_miss_message(), "No dictionary entry found.")
            save.assert_called_once_with({"ai_hint_seen": True})

    def test_missing_file_opens_setup_without_clearing_the_card(self):
        del self.app._ai_action
        self.app.config.model_path = Path("missing-model.gguf")
        self.app._request_ai_setup = Mock()
        self.assertEqual(self.app._ai_action(), "Locate model")
        self.app._handle_retry_request(self.term)
        self.app._request_ai_setup.assert_called_once()
        self.app.popup.post_switch_request.assert_not_called()

    def test_gpu_startup_failure_retries_once_on_cpu_without_changing_saved_preference(self):
        self.app.tray = Mock()
        self.app.server.ensure_running.side_effect = [RuntimeError("Could not load GPU"), None]
        cpu = AppConfig(server_exe=Path("cpu/llama-server.exe"), gpu_layers=0)
        with patch("src.main.select_engine", return_value=cpu), patch("src.main.update_user_config") as save:
            self.lookup(stream("CPU result", "stop"), retry_with_ai=True)
            self.assertEqual(self.app.server.ensure_running.call_count, 2)
            self.assertEqual(self.app.config.gpu_layers, 0)
            self.assertEqual(self.app.config.server_exe, cpu.server_exe)
            self.app.popup.post_done.assert_called_once()
            save.assert_not_called()

    def test_external_models_with_same_filename_have_separate_caches(self):
        self.app.config.model_path = Path("one/custom.gguf")
        self.lookup(stream("First", "stop"))
        self.app.config.model_path = Path("two/custom.gguf")
        self.lookup(stream("Second", "stop"))
        self.assertEqual(self.app.cache.count(), 2)

    def test_only_the_completed_retry_is_cached(self):
        self.lookup(stream("Discard me", "length"), stream("Complete", "stop"))
        self.assertEqual(self.budgets(), [480, 960])
        self.assertEqual(self.app.popup.post_begin_stream.call_count, 2)
        self.assertEqual(self.app.cache.get(self.term, self.cache_model()), "Complete")
        self.app.popup.post_done.assert_called_once()
        self.lookup()
        self.app.popup.post_lookup_result.assert_called_once()
        self.assertEqual(self.conn.request.call_count, 2)

    def test_two_cutoffs_show_only_last_partial_and_preserve_previous_good_answer(self):
        self.app.config.max_tokens = 1
        self.app.cache.put(self.term, self.cache_model(), "Good answer")
        self.lookup(stream("First", "length"), stream("Second", "length"), retry_with_ai=True)
        self.assertEqual(self.budgets(), [1, 2])
        message = self.app.popup.post_error.call_args.args[1]
        self.assertIn("Incomplete answer", message)
        self.app.popup.post_status.assert_called_with(1, "Incomplete answer")
        self.assertIn("Second", message)
        self.assertNotIn("First", message)
        self.assertEqual(self.app.cache.get(self.term, self.cache_model()), "Good answer")
        self.app.popup.post_done.assert_not_called()

    def test_no_retry_when_no_extra_context_remains(self):
        self.app.config.context_size = 200 + 120 + 1
        self.lookup(stream("Partial", "length"))
        self.assertEqual(self.budgets(), [120])
        self.assertEqual(self.app.cache.count(), 0)
        self.app.popup.post_error.assert_called_once()

    def test_quick_ask_retains_question_and_skips_lookup_cache(self):
        self.app.cache.put(self.term, self.cache_model(), "Old explanation")
        with patch("src.main.lookup_definition") as dictionary:
            self.lookup(stream("Technology", "stop"), follow_up=("", "What field?"), initial_question="What field?")
            dictionary.assert_not_called()
        messages = json.loads(self.conn.request.call_args.kwargs["body"])["messages"]
        self.assertEqual([m["role"] for m in messages], ["system", "user"])
        self.assertIn(self.term, messages[1]["content"])
        self.assertTrue(messages[1]["content"].endswith("What field?"))
        self.assertEqual(self.app.cache.get(self.term, self.cache_model()), "Old explanation")
        self.lookup(stream("IT", "stop"), follow_up=("Technology", "Abbreviation?"), initial_question="What field?")
        later = json.loads(self.conn.request.call_args.kwargs["body"])["messages"]
        self.assertEqual(later[:2], messages)
        self.assertEqual([m["content"] for m in later[2:]], ["Technology", "Abbreviation?"])

    def test_quick_ask_warms_server_without_inference(self):
        self.app._is_shutting_down = False
        self.app._switch_cancel = threading.Event()
        self.app._warm_model()
        self.app.server.ensure_running.assert_called_once_with(cancelled=self.app._switch_cancel)
        self.conn.request.assert_not_called()

    def test_follow_up_retry_respects_remaining_context(self):
        self.app.config.context_size = 200 + 600 + 1
        self.lookup(stream("Partial", "length"), stream("Done", "stop"), follow_up=("Answer", "Why?"))
        self.assertEqual(self.budgets(), [480, 600])
        self.app.popup.post_begin_stream.assert_called_once_with(1)
        self.app.popup.post_done.assert_called_once()
        self.assertEqual(self.app.cache.count(), 0)

    def test_cancelled_reply_never_retries_or_caches(self):
        self.app.popup.post_token.side_effect = lambda *_: self.cancel.set()
        self.lookup(stream("Partial", "length"))
        self.assertEqual(self.budgets(), [480])
        self.app.popup.post_error.assert_not_called()
        self.app.popup.post_done.assert_not_called()
        self.assertEqual(self.app.cache.count(), 0)

    def test_missing_completion_or_malformed_stream_cannot_be_cached(self):
        for end in (b"data: [DONE]\n", b"", b"data: {broken}\n"):
            with self.subTest(end=end):
                self.app.popup.reset_mock()
                self.lookup(stream("Partial", None, end))
                self.app.popup.post_error.assert_called_once()
                self.app.popup.post_done.assert_not_called()
                self.assertEqual(self.app.cache.count(), 0)

    def test_long_passages_use_the_entire_text_for_generation_and_cache(self):
        prefix = "The board discussed the deadline. " * 60
        for ending in ("Monday", "Friday"):
            self.term = prefix + ending
            self.lookup(stream(ending, "stop"))
            messages = json.loads(self.conn.request.call_args.kwargs["body"])["messages"]
            content = messages[-1]["content"]
            self.assertIn(self.term, content)
            self.assertIn("3 to 5 short sentences", content.split(self.term)[1])
            self.assertNotIn("bullets", messages[0]["content"])
            self.assertEqual(self.app.cache.get(self.term, self.cache_model()), ending)
        self.assertEqual(self.app.cache.count(), 2)

    def test_long_selection_follow_up_uses_source_without_summary_request(self):
        self.term = "The room will close for repairs. " * 60 + 'The notice says "April 8".'
        self.lookup(stream("April 8", "stop"), follow_up=("Repairs are planned.", "When?"))
        messages = json.loads(self.conn.request.call_args.kwargs["body"])["messages"]
        self.assertEqual(messages[1]["content"], "Highlighted quote: " + json.dumps(self.term))
        self.assertEqual(messages[-1]["content"], "When?")
        self.assertNotIn("neutral summary", messages[0]["content"])

    def test_oversized_selection_is_rejected_before_generation(self):
        self.app.client._count_prompt_tokens.return_value = self.app.config.context_size - 100
        self.lookup()
        self.conn.request.assert_not_called()
        self.assertIn("Selection too long", self.app.popup.post_error.call_args.args[1])
        self.assertEqual(self.app.cache.count(), 0)
