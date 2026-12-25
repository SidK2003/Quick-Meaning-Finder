"""Offline setup, runtime reuse and recovery without network or GPU dependencies."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import sys
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from src.gpu_check import GPU

from src import ai_setup
from src.config import AppConfig, load_config, save_user_config


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "QMF"
        self.server = self.root / "runtime" / "llama" / "llama-server.exe"
        self.model = Path(temp.name) / "my model.gguf"
        self.model.write_bytes(b"GGUFexample")
        self.cfg = AppConfig(server_exe=self.server, ai_enabled=False, gpu_layers=0)
        self.report = Mock()

    def prepare(self, preset="local", gpu=None):
        return ai_setup.prepare_ai(self.cfg, self.root, preset, self.model, gpu, self.report, Event())

    def test_skip_needs_no_engine_or_model(self):
        self.model.unlink()
        self.assertFalse(self.prepare("skip").ai_enabled)
        self.assertFalse(self.root.exists())
        self.report.assert_not_called()

    def test_invalid_local_file_does_not_start_setup(self):
        self.model.write_bytes(b"wrong format")
        with self.assertRaisesRegex(ValueError, "GGUF"):
            self.prepare()
        self.assertFalse(self.root.exists())

    @patch("src.ai_setup.download_model", side_effect=AssertionError("unexpected model download"))
    @patch("src.ai_setup.download_llama_server", side_effect=AssertionError("unexpected server download"))
    @patch("src.ai_setup.check_engine")
    @patch("src.ai_setup.probe_model")
    def test_local_file_uses_bundle_then_reuses_it(self, probe, check, server_download, model_download):
        bundle = self.root.parent / "engine.zip"
        with ZipFile(bundle, "w") as archive:
            archive.writestr("llama-server.exe", b"engine")
            archive.writestr("ggml-vulkan.dll", b"test")
        with patch.object(ai_setup, "BUNDLE", bundle), patch("src.gpu_check.BUNDLE", bundle):
            candidate = self.prepare()
        self.assertEqual(candidate.model_path, self.model)
        self.assertEqual(candidate.known_models, (self.model,))
        self.assertTrue(candidate.ai_enabled)
        self.assertFalse(self.cfg.ai_enabled)
        self.assertFalse((self.root / "models").exists())
        self.assertFalse(candidate.server_exe.with_name("ggml-vulkan.dll").exists())
        self.assertEqual(candidate.server_exe.read_bytes(), b"engine")
        self.assertEqual(self.prepare().server_exe, candidate.server_exe)
        self.assertEqual(probe.call_count, 2)
        check.assert_called_with(candidate.server_exe)

    @patch("src.ai_setup.check_engine")
    def test_existing_flat_runtime_and_failed_probe_preserve_config(self, check):
        self.server.parent.mkdir(parents=True)
        self.server.touch()
        with patch.object(ai_setup, "probe_model", side_effect=RuntimeError("No reply")):
            with self.assertRaisesRegex(RuntimeError, "No reply"):
                self.prepare()
        check.assert_called_once_with(self.server)
        self.assertFalse(self.cfg.ai_enabled)
        self.assertFalse((self.root / "data" / "config.json").exists())

    def test_failed_cuda_download_keeps_cpu_runtime(self):
        cpu = self.server.parent / "cpu" / self.server.name
        cpu.parent.mkdir(parents=True)
        cpu.write_bytes(b"working")
        with patch.object(ai_setup, "download_llama_server", side_effect=OSError("offline")):
            with self.assertRaisesRegex(OSError, "offline"):
                self.prepare(gpu=GPU("NVIDIA", "CUDA0"))
        self.assertEqual(cpu.read_bytes(), b"working")
        self.assertFalse((self.server.parent / "cuda").exists())

    def test_settings_round_trip_and_legacy_defaults(self):
        config_path = self.root / "data" / "config.json"
        config_path.parent.mkdir(parents=True)
        config_path.write_text("{}")
        with patch("src.config.USER_CONFIG_FILE", config_path), patch("src.config.APP_ROOT", self.root):
            self.assertTrue(load_config(prepare_environment=False).ai_enabled)
            self.cfg.ai_hint_seen = True
            self.cfg.manual_models = (self.model,)
            self.cfg.model_path = self.model
            self.cfg.known_models = (self.model, self.root / "models" / "two.gguf")
            save_user_config(self.cfg, root=self.root)
            saved = load_config(prepare_environment=False)
            self.assertFalse(saved.ai_enabled)
            self.assertTrue(saved.ai_hint_seen)
            self.assertEqual(saved.manual_models, (self.model,))
            self.assertEqual(saved.model_path, self.model)
            self.assertEqual(saved.server_exe, self.server)
            self.assertEqual(saved.known_models, self.cfg.known_models)

    def test_selection_toggle_config_default_custom_and_disabled(self):
        config_path = self.root / "data" / "config.json"
        with patch("src.config.USER_CONFIG_FILE", config_path), patch("src.config.APP_ROOT", self.root):
            self.assertEqual(load_config(prepare_environment=False).selection_toggle_hotkey, "Ctrl+Space")
            for shortcut in ("Ctrl+Alt+B", ""):
                self.cfg.selection_toggle_hotkey = shortcut
                save_user_config(self.cfg, root=self.root)
                self.assertEqual(load_config(prepare_environment=False).selection_toggle_hotkey, shortcut)

    @patch("src.ai_setup.prepare_engine")
    @patch("src.ai_setup.probe_model")
    def test_relocation_updates_only_the_missing_entry_after_success(self, probe, engine):
        old = self.model.with_name("old.gguf")
        other = self.model.with_name("other.gguf")
        self.cfg.known_models = (old, other)
        self.cfg.manual_models = (old,)
        candidate = ai_setup.prepare_ai(
            self.cfg, self.root, "local", self.model, None, self.report, Event(), relocate=old,
        )
        self.assertEqual(candidate.known_models, (other, self.model))
        self.assertEqual(candidate.manual_models, (self.model,))
        self.assertEqual(self.cfg.known_models, (old, other))
        self.cfg = candidate
        self.assertEqual(self.prepare().known_models, candidate.known_models)

    @unittest.skipUnless(sys.platform == "win32", "Windows tray")
    def test_menu_tracks_folder_and_external_files_and_ends_with_add(self):
        from src.tray import TrayController
        import pystray

        models = self.root / "models"
        models.mkdir(parents=True)
        local = models / self.model.name
        local.write_bytes(b"GGUFexample")
        (models / "invalid.gguf").write_bytes(b"invalid")
        tray = TrayController.__new__(TrayController)
        tray._get_known_models = lambda: (local, self.model)
        tray._get_manual_models = lambda: (self.model,)
        tray._get_model_path = lambda: self.model
        tray._ai_enabled = lambda: True
        tray._on_select_model = Mock()
        added = []
        tray._on_add_model = lambda: added.append(True)
        with patch("src.tray.MODELS_DIR", models):
            menu = pystray.Menu(tray._model_items)
            items = list(menu)
            self.assertEqual(len(items), 4)
            self.assertEqual(items[-1].text, "Add Model…")
            items[-1](None)
            self.assertEqual(added, [True])
            self.assertNotEqual(items[0].text, items[1].text)
            active = next(item for item in items if item.checked)
            self.assertIn("(manually added)", active.text)
            active(None)
            tray._on_select_model.assert_called_once_with(self.model)
            self.model.unlink()
            self.assertTrue(any(item.text.startswith("Locate ") for item in menu))

    @patch("src.ai_setup.prepare_engine")
    @patch("src.ai_setup.probe_model")
    def test_only_explicit_file_picks_mark_model_manual(self, probe, engine):
        self.assertFalse(self.prepare().manual_models)
        self.cfg = ai_setup.prepare_ai(
            self.cfg, self.root, "local", self.model, None, self.report, Event(), manually_added=True,
        )
        self.assertEqual(self.prepare().manual_models, (self.model,))
