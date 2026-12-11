"""Unit tests for maintenance.py."""

import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from Pi_Zero.scripts.maintenance import (
    check_maintenance_remote,
    find_active_flag_files_local,
    find_local_boot_partitions,
    get_maintenance_status_local,
    get_recordings_flag_dirs,
    main,
    set_maintenance_local,
    set_maintenance_remote,
)


class TestMaintenance(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.TemporaryDirectory()
        self.boot_dir = self.test_dir.name

    def tearDown(self):
        self.test_dir.cleanup()

    def test_get_maintenance_status_initially_false(self):
        self.assertFalse(get_maintenance_status_local(self.boot_dir))

    def test_set_maintenance_local_enable_and_disable(self):
        # Enable
        success = set_maintenance_local(self.boot_dir, enable=True)
        self.assertTrue(success)
        self.assertTrue(get_maintenance_status_local(self.boot_dir))
        self.assertTrue(os.path.exists(os.path.join(self.boot_dir, "maintenance")))
        self.assertTrue(os.path.exists(os.path.join(self.boot_dir, "no_shutdown")))

        # Disable
        success = set_maintenance_local(self.boot_dir, enable=False)
        self.assertTrue(success)
        self.assertFalse(get_maintenance_status_local(self.boot_dir))
        self.assertFalse(os.path.exists(os.path.join(self.boot_dir, "maintenance")))
        self.assertFalse(os.path.exists(os.path.join(self.boot_dir, "no_shutdown")))

    @patch("os.path.isdir")
    @patch("os.access")
    def test_find_local_boot_partitions(self, mock_access, mock_isdir):
        mock_isdir.side_effect = lambda p: p == "/Volumes/bootfs"
        mock_access.return_value = True

        partitions = find_local_boot_partitions()
        self.assertIn("/Volumes/bootfs", partitions)

    @patch("subprocess.run")
    def test_set_maintenance_remote_enable(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0)
        res = set_maintenance_remote("david@pi-3", enable=True)
        self.assertTrue(res)
        mock_run.assert_called_once()
        cmd = mock_run.call_args[0][0][-1]
        self.assertIn("touch", cmd)
        self.assertIn("enable NetworkManager.service", cmd)
        self.assertIn("start NetworkManager.service", cmd)

    @patch("subprocess.run")
    def test_set_maintenance_remote_disable(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0)
        res = set_maintenance_remote("david@pi-3", enable=False)
        self.assertTrue(res)
        mock_run.assert_called_once()
        cmd = mock_run.call_args[0][0][-1]
        self.assertIn("rm -f", cmd)
        self.assertNotIn("stop NetworkManager.service", cmd)
        self.assertIn("disable NetworkManager.service", cmd)

    @patch("shutil.which", return_value="/bin/systemctl")
    @patch("subprocess.run")
    def test_set_maintenance_local_networkmanager(self, mock_run, mock_which):
        # Enable (Bench mode)
        set_maintenance_local(self.boot_dir, enable=True, toggle_hardware=True)
        calls = [c[0][0] for c in mock_run.call_args_list]
        self.assertTrue(any("enable" in c and "NetworkManager.service" in c for c in calls))
        self.assertTrue(any("start" in c and "NetworkManager.service" in c for c in calls))

        mock_run.reset_mock()

        # Disable (Field mode)
        set_maintenance_local(self.boot_dir, enable=False, toggle_hardware=True)
        calls = [c[0][0] for c in mock_run.call_args_list]
        self.assertFalse(any("stop" in c and "NetworkManager.service" in c for c in calls))
        self.assertTrue(any("disable" in c and "NetworkManager.service" in c for c in calls))

    @patch("subprocess.run")
    def test_check_maintenance_remote(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0)
        self.assertTrue(check_maintenance_remote("david@pi-3"))

        mock_run.return_value = MagicMock(returncode=1)
        self.assertFalse(check_maintenance_remote("david@pi-3"))

        mock_run.return_value = MagicMock(returncode=255)
        self.assertIsNone(check_maintenance_remote("david@pi-3"))

    @patch("Pi_Zero.scripts.maintenance.find_local_boot_partitions")
    def test_main_local_enable(self, mock_find):
        mock_find.return_value = [self.boot_dir]
        with patch("sys.argv", ["maintenance.py", "on"]):
            code = main()
            self.assertEqual(code, 0)
            self.assertTrue(get_maintenance_status_local(self.boot_dir))

    @patch("Pi_Zero.scripts.maintenance.find_local_boot_partitions")
    def test_main_local_status(self, mock_find):
        mock_find.return_value = [self.boot_dir]
        set_maintenance_local(self.boot_dir, enable=True)
        with patch("sys.argv", ["maintenance.py", "status"]):
            code = main()
            self.assertEqual(code, 0)

    def test_hardware_toggling_in_config_txt(self):
        config_path = os.path.join(self.boot_dir, "config.txt")
        with open(config_path, "w") as f:
            f.write("dtoverlay=disable-bt\n")

        # Field mode: should disable Wi-Fi and HDMI
        set_maintenance_local(self.boot_dir, enable=False, toggle_hardware=True)
        with open(config_path, "r") as f:
            content = f.read()
        self.assertIn("dtoverlay=disable-wifi", content)
        self.assertIn("hdmi_blanking=2", content)

        # Bench mode: should comment out disable-wifi and hdmi_blanking
        set_maintenance_local(self.boot_dir, enable=True, toggle_hardware=True)
        with open(config_path, "r") as f:
            content = f.read()
        self.assertIn("# dtoverlay=disable-wifi", content)
        self.assertIn("# hdmi_blanking=2", content)

    @patch("Pi_Zero.scripts.maintenance.find_local_boot_partitions")
    def test_main_bench_and_field_actions(self, mock_find):
        mock_find.return_value = [self.boot_dir]
        config_path = os.path.join(self.boot_dir, "config.txt")
        with open(config_path, "w") as f:
            f.write("dtoverlay=disable-bt\n")

        # Run field
        with patch("sys.argv", ["maintenance.py", "field"]):
            code = main()
            self.assertEqual(code, 0)
            self.assertFalse(get_maintenance_status_local(self.boot_dir))

        # Run bench
        with patch("sys.argv", ["maintenance.py", "bench"]):
            code = main()
            self.assertEqual(code, 0)
            self.assertTrue(get_maintenance_status_local(self.boot_dir))

    def test_field_mode_cleans_extra_boot_and_recordings_flags(self):
        with tempfile.TemporaryDirectory() as extra_boot, tempfile.TemporaryDirectory() as rec_dir:
            for d in (self.boot_dir, extra_boot, rec_dir):
                for name in ("maintenance", "no_shutdown"):
                    with open(os.path.join(d, name), "w") as f:
                        f.write("")

            self.assertTrue(
                get_maintenance_status_local(self.boot_dir, extra_flag_dirs=[extra_boot, rec_dir])
            )
            active_flags = find_active_flag_files_local(
                self.boot_dir, extra_flag_dirs=[extra_boot, rec_dir]
            )
            self.assertEqual(len(active_flags), 6)

            with patch(
                "Pi_Zero.scripts.maintenance.get_recordings_flag_dirs", return_value=[rec_dir]
            ):
                ok = set_maintenance_local(
                    self.boot_dir,
                    enable=False,
                    toggle_hardware=False,
                    extra_flag_dirs=[extra_boot],
                )

            self.assertTrue(ok)
            self.assertFalse(
                get_maintenance_status_local(self.boot_dir, extra_flag_dirs=[extra_boot, rec_dir])
            )
            for d in (self.boot_dir, extra_boot, rec_dir):
                for name in ("maintenance", "no_shutdown"):
                    self.assertFalse(os.path.exists(os.path.join(d, name)))

    def test_get_recordings_flag_dirs_includes_sudo_user(self):
        with patch.dict(os.environ, {"SUDO_USER": "alice"}, clear=False):
            dirs = get_recordings_flag_dirs()
        self.assertIn("/home/alice/Wild_Life_Recordings", dirs)
        self.assertIn("/home/alice/SquirrelFeeder/Wild_Life_Recordings", dirs)
        self.assertIn("/home/david/Wild_Life_Recordings", dirs)
        self.assertIn("/var/media/Wild_Life_Recordings", dirs)

    @patch("Pi_Zero.scripts.maintenance.find_local_boot_partitions")
    def test_main_field_cleans_companion_boot_partition(self, mock_find):
        with tempfile.TemporaryDirectory() as companion_boot:
            mock_find.return_value = [self.boot_dir, companion_boot]
            with open(os.path.join(companion_boot, "maintenance"), "w") as f:
                f.write("")
            with open(os.path.join(companion_boot, "no_shutdown"), "w") as f:
                f.write("")

            with patch("sys.argv", ["maintenance.py", "field", "--no-hardware-toggle"]):
                code = main()
                self.assertEqual(code, 0)

            self.assertFalse(os.path.exists(os.path.join(companion_boot, "maintenance")))
            self.assertFalse(os.path.exists(os.path.join(companion_boot, "no_shutdown")))


if __name__ == "__main__":
    unittest.main()
