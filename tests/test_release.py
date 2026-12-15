"""Protect the public bundle from local data and test the logon task contract."""

from pathlib import PurePosixPath
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import build_release
import login_startup as startup


class LogonTaskTests(unittest.TestCase):
    def task_data(self):
        sid = "S-1-5-21-1-2-3-1001"
        command = r"C:\划词即译\SelectionTranslator.exe"
        return startup.task_definition(sid, command, "--startup", r"C:\划词即译")

    def test_task_is_user_scoped_limited_and_has_a_delayed_trigger(self):
        task = ET.fromstring(ET.tostring(self.task_data().getroot()))
        self.assertTrue(startup.task_enabled(task))
        self.assertEqual(task.findtext("t:Triggers/t:LogonTrigger/t:Delay", namespaces=startup.NS), "PT10S")
        self.assertEqual(task.findtext("t:Principals/t:Principal/t:RunLevel", namespaces=startup.NS),
                         "LeastPrivilege")
        self.assertEqual(task.findtext("t:Actions/t:Exec/t:Arguments", namespaces=startup.NS), "--startup")

    def test_query_handles_mismatched_xml_encoding_declaration(self):
        raw = ET.tostring(self.task_data().getroot(), encoding="unicode")
        data = ('<?xml version="1.0" encoding="UTF-16"?>\r\n' + raw).encode("utf-8")
        with patch.object(startup, "run_system", return_value=SimpleNamespace(returncode=0, stdout=data)):
            task = startup.registered_task()
        self.assertTrue(startup.task_enabled(task))
        self.assertIn("划词即译", task.findtext("t:Actions/t:Exec/t:Command", namespaces=startup.NS))

    def test_disabled_logon_never_registers_a_missing_task(self):
        missing = SimpleNamespace(returncode=1, stdout=b"")
        with patch.object(startup, "run_system", return_value=missing) as run:
            startup.set_enabled(False, "translator.pyw")
        run.assert_called_once_with("schtasks.exe", "/Query", "/TN", startup.TASK_NAME, "/XML")

    def test_disabling_an_owned_task_targets_only_that_task(self):
        task = ET.fromstring(ET.tostring(self.task_data().getroot()))
        with patch.object(startup, "registered_task", return_value=task), patch.object(
            startup, "run_system", return_value=SimpleNamespace(returncode=0),
        ) as run:
            startup.set_enabled(False, "translator.pyw")
        run.assert_called_once_with("schtasks.exe", "/Change", "/TN", startup.TASK_NAME, "/Disable")

    def test_a_task_without_a_logon_trigger_is_not_enabled_for_logon(self):
        task = ET.fromstring(ET.tostring(self.task_data().getroot()))
        task.remove(task.find("t:Triggers", startup.NS))
        self.assertFalse(startup.task_enabled(task))


class ReleaseTests(unittest.TestCase):
    def test_launcher_uses_the_relative_bundled_runtime_and_script(self):
        self.assertIn(r'"%~dp0runtime\pythonw.exe" -B "%~dp0app\translator.pyw"', build_release.LAUNCH_COMMAND)
        self.assertNotIn("\t", build_release.LAUNCH_COMMAND)

    def test_rejects_local_settings_and_possible_authentication_tokens(self):
        for relative, data in (
            ("_internal/settings.json", b"{}"),
            ("_internal/.git/config", b"{}"),
            ("README.md", b"sk-" + b"a" * 24),
        ):
            with self.subTest(relative=relative):
                with self.assertRaises(ValueError):
                    build_release.check_release_file(PurePosixPath(relative), data)

    def test_archive_rejects_a_private_file_even_if_created_outside_the_builder(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "candidate.zip"
            with ZipFile(path, "w") as archive:
                archive.writestr(f"{build_release.NAME}/app/settings.json", "{}")
            with self.assertRaisesRegex(ValueError, "Private file in release"):
                build_release.check_archive(path)

    def test_archive_rejects_a_build_download_at_the_bundle_root(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "candidate.zip"
            with ZipFile(path, "w") as archive:
                archive.writestr(f"{build_release.NAME}/python-embed.zip", b"downloaded runtime")
            with self.assertRaisesRegex(ValueError, "Unexpected file in release"):
                build_release.check_archive(path)


if __name__ == "__main__":
    unittest.main()
