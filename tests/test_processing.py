"""Processing selection, mode changes and failure recovery without a GPU."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import pystray

from src.ai_setup import select_engine
from src.config import AppConfig, load_config, save_user_config
from src.gpu_check import GPU, parse_devices, preferred_gpu
from src.llm_server import gpu_offload_verified
from src.main import QuickMeaningApp
from src.tray import TrayController


INTEGRATED = GPU("AMD Radeon(TM) Graphics", "Vulkan0", True)
DEDICATED = GPU("AMD Radeon RX 9070 XT", "Vulkan1")


class ProcessingTests(unittest.TestCase):
    def test_uma_is_not_dedicated_even_with_more_available_memory(self):
        devices = parse_devices("""
0.2 D ggml_vulkan: 0 = AMD Radeon(TM) Graphics (AMD) | uma: 1 | fp16: 1
0.2 D ggml_vulkan: 1 = AMD Radeon RX 9070 XT (AMD) | uma: 0 | fp16: 1
Available devices:
  Vulkan0: AMD Radeon(TM) Graphics (18000 MiB, 16000 MiB free)
  Vulkan1: AMD Radeon RX 9070 XT (16000 MiB, 12000 MiB free)
""")
        self.assertEqual(devices, [INTEGRATED, DEDICATED])
        self.assertEqual(preferred_gpu(AppConfig(), devices), DEDICATED)
        self.assertIsNone(preferred_gpu(AppConfig(), [INTEGRATED]))
        cfg = AppConfig(gpu_name=INTEGRATED.name, gpu_device="Vulkan1")
        self.assertEqual(preferred_gpu(cfg, devices), INTEGRATED)
        self.assertIsNone(preferred_gpu(cfg, [DEDICATED]))

    def test_device_changes_and_mode_round_trip(self):
        cfg = AppConfig(gpu_layers=0)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch("src.ai_setup.prepare_engine", side_effect=lambda root, b, report: root / b / "server"), \
                 patch("src.ai_setup.list_devices", return_value=[DEDICATED]):
                cfg = select_engine(cfg, root, GPU(DEDICATED.name, "Vulkan0"), print)
                self.assertEqual(cfg.gpu_device, "Vulkan1")
                self.assertEqual(cfg.server_exe.parent.name, "vulkan")
                cfg = select_engine(cfg, root, None, print)
                self.assertEqual(cfg.server_exe.parent.name, "cpu")
                path = save_user_config(cfg, root=root)
                with patch("src.config.USER_CONFIG_FILE", path), patch("src.config.APP_ROOT", root):
                    cfg = load_config(prepare_environment=False)
                self.assertEqual(cfg.gpu_layers, 0)
                self.assertEqual(preferred_gpu(cfg, [INTEGRATED, DEDICATED]), DEDICATED)
                with self.assertRaisesRegex(RuntimeError, "unavailable"):
                    select_engine(cfg, root, INTEGRATED, print)

    def test_require_positive_offload_on_requested_device(self):
        log = "offloaded 23/25 layers to GPU\nload_tensors: Vulkan1 model buffer size = 1211.05 MiB"
        self.assertTrue(gpu_offload_verified(log, "Vulkan1"))
        self.assertFalse(gpu_offload_verified(log, "Vulkan0"))
        self.assertFalse(gpu_offload_verified(log.replace("23/", "0/"), "Vulkan1"))
        self.assertFalse(gpu_offload_verified(log.replace("1211.05", "0.00"), "Vulkan1"))

    def test_tray_device_actions_and_cpu_only(self):
        tray = TrayController.__new__(TrayController)
        tray._get_gpus = lambda: [DEDICATED, INTEGRATED]
        tray._get_selected_gpu = lambda: DEDICATED
        tray._on_select_mode = Mock()
        items = list(pystray.Menu(tray._mode_items))
        self.assertEqual([item.checked for item in items], [True, False, False])
        items[1](None)
        tray._on_select_mode.assert_called_with(INTEGRATED)
        items[2](None)
        tray._on_select_mode.assert_called_with(None)
        tray._get_gpus = lambda: []
        tray._get_selected_gpu = lambda: None
        cpu, unavailable = list(pystray.Menu(tray._mode_items))
        self.assertTrue(cpu.checked)
        self.assertFalse(unavailable.enabled)

    def test_source_download_detected_without_a_settings_file(self):
        with TemporaryDirectory() as tmp:
            runtime = Path(tmp)
            server = runtime / "vulkan" / "llama-server.exe"
            server.parent.mkdir()
            server.touch()
            with patch("src.config.RUNTIME_DIR", runtime), patch("src.config.USER_CONFIG_FILE", runtime / "missing"), \
                 patch("src.config.AppConfig", return_value=AppConfig(server_exe=runtime / server.name)):
                self.assertEqual(load_config(prepare_environment=False).server_exe, server)

    def test_missing_gpu_falls_back_without_saving(self):
        app = QuickMeaningApp.__new__(QuickMeaningApp)
        app.config = AppConfig(gpu_name=DEDICATED.name, gpu_device=DEDICATED.device)
        app._gpus = [INTEGRATED]
        with patch("src.main.diagnostics.record_failure"), \
             patch("src.main.select_engine", return_value=AppConfig(server_exe=Path("cpu"))), \
             patch("src.main.update_user_config") as save:
            app._restore_processing_mode()
            self.assertEqual(app.config.gpu_layers, 0)
            self.assertEqual(app.config.server_exe, Path("cpu"))
            self.assertIsNone(app._selected_gpu())
            save.assert_not_called()

    def test_diagnostics_do_not_echo_paths_prompts_logs_or_corrupted_error(self):
        from src import diagnostics
        with TemporaryDirectory() as tmp:
            log = Path(tmp) / "private.log"
            log.write_text("very private selection")
            cfg = AppConfig(log_path=log, model_path=Path("secret user/custom model.gguf"))
            with patch.object(diagnostics, "engine_version", return_value="b13171"), \
                 patch.object(diagnostics, "driver_version", return_value="1.2.3"):
                diagnostics.record_failure(cfg, "offload")
                text = diagnostics.report(cfg, [DEDICATED], DEDICATED, False, False)
                self.assertIn("GPU offload not verified", text)
                self.assertIn("Local GGUF", text)
                for sensitive in (tmp, "secret", "private", "custom model"):
                    self.assertNotIn(sensitive, text)
                log.with_name("engine-error.txt").write_text("cuda secret")
                self.assertEqual(diagnostics.last_failure(cfg), "None recorded")
