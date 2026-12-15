"""Manage the app's Windows logon task for the current account."""

import argparse
import codecs
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET


TASK_NAME = r"\DeepSeekSelectionTranslator"
DESCRIPTION = "Starts the DeepSeek selection translator in the current Windows desktop session."
NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}


def run_system(command, *arguments):
    executable = Path(os.environ["SystemRoot"]) / "System32" / command
    try:
        return subprocess.run(
            [str(executable), *arguments], stdin=subprocess.DEVNULL, capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW, timeout=8,
        )
    except subprocess.TimeoutExpired as error:
        raise OSError("Windows Task Scheduler did not respond.") from error


def registered_task():
    result = run_system("schtasks.exe", "/Query", "/TN", TASK_NAME, "/XML")
    if result.returncode:
        return None
    try:
        task = parse_task_xml(result.stdout)
    except (ET.ParseError, UnicodeError) as error:
        raise OSError("Windows returned unreadable task settings.") from error
    if task.findtext("t:RegistrationInfo/t:Description", namespaces=NS) != DESCRIPTION:
        raise OSError("The task name belongs to another application.")
    return task


def parse_task_xml(data):
    # SchTasks can pipe console-encoded text with a UTF-16 declaration.
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        text = data.decode("utf-16")
    elif data.startswith(b"<\0"):
        text = data.decode("utf-16-le")
    elif data.startswith(b"\0<"):
        text = data.decode("utf-16-be")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("oem")
    return ET.fromstring(re.sub(r"^\s*<\?xml[^?]*\?>", "", text, count=1))


def task_enabled(task):
    if task is None or task.findtext("t:Settings/t:Enabled", "true", NS).lower() != "true":
        return False
    return any(trigger.findtext("t:Enabled", "true", NS).lower() == "true"
               for trigger in task.findall("t:Triggers/t:LogonTrigger", NS))


def is_enabled():
    return task_enabled(registered_task())


def launch_command(entry):
    executable = Path(sys.executable)
    pythonw = executable.with_name("pythonw.exe")
    if not pythonw.is_file():
        raise OSError("pythonw.exe was not found.")
    entry = Path(entry).resolve()
    arguments = subprocess.list2cmdline(["-B", str(entry), "--startup"])
    return str(pythonw), arguments, str(entry.parent)


def uses_launch_command(task, command, arguments, directory):
    actions = task.findall("t:Actions/*", NS)
    if len(actions) != 1 or actions[0].tag != f"{{{NS['t']}}}Exec":
        return False
    action = actions[0]
    return (
        os.path.normcase(action.findtext("t:Command", "", NS)) == os.path.normcase(command)
        and action.findtext("t:Arguments", "", NS) == arguments
        and os.path.normcase(action.findtext("t:WorkingDirectory", "", NS)) == os.path.normcase(directory)
    )


def task_definition(sid, command, arguments, directory):
    task = ET.Element("Task", version="1.2", xmlns=NS["t"])
    registration = ET.SubElement(task, "RegistrationInfo")
    ET.SubElement(registration, "Description").text = DESCRIPTION
    trigger = ET.SubElement(ET.SubElement(task, "Triggers"), "LogonTrigger")
    ET.SubElement(trigger, "Enabled").text = "true"
    ET.SubElement(trigger, "UserId").text = sid
    ET.SubElement(trigger, "Delay").text = "PT10S"
    principal = ET.SubElement(ET.SubElement(task, "Principals"), "Principal", id="Author")
    ET.SubElement(principal, "UserId").text = sid
    ET.SubElement(principal, "LogonType").text = "InteractiveToken"
    ET.SubElement(principal, "RunLevel").text = "LeastPrivilege"
    settings = ET.SubElement(task, "Settings")
    for name, value in (
        ("MultipleInstancesPolicy", "IgnoreNew"),
        ("DisallowStartIfOnBatteries", "false"),
        ("StopIfGoingOnBatteries", "false"),
        ("Enabled", "true"),
        ("ExecutionTimeLimit", "PT0S"),
    ):
        ET.SubElement(settings, name).text = value
    action = ET.SubElement(ET.SubElement(task, "Actions", Context="Author"), "Exec")
    ET.SubElement(action, "Command").text = command
    ET.SubElement(action, "Arguments").text = arguments
    ET.SubElement(action, "WorkingDirectory").text = directory
    return ET.ElementTree(task)


def set_enabled(enabled, entry):
    task = registered_task()
    if not enabled:
        if task_enabled(task):
            result = run_system("schtasks.exe", "/Change", "/TN", TASK_NAME, "/Disable")
            if result.returncode:
                raise OSError("Could not disable the logon task.")
        return

    command, arguments, directory = launch_command(entry)
    if task_enabled(task) and uses_launch_command(task, command, arguments, directory):
        return

    identity = run_system("whoami.exe", "/user", "/fo", "csv", "/nh")
    match = re.search(rb"S-\d+(?:-\d+)+", identity.stdout.replace(b"\0", b""))
    if identity.returncode or not match:
        raise OSError("Could not identify the current Windows account.")
    with tempfile.TemporaryDirectory(prefix="selection-translator-") as temporary:
        path = Path(temporary) / "logon.xml"
        task_definition(match.group().decode("ascii"), command, arguments, directory).write(
            path, encoding="utf-16", xml_declaration=True,
        )
        options = ["/Create", "/TN", TASK_NAME, "/XML", str(path)]
        if task is not None:
            options.append("/F")
        result = run_system("schtasks.exe", *options)
        if result.returncode:
            raise OSError("Could not register the logon task.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "install"))
    mode = parser.parse_args().mode
    entry = Path(__file__).with_name("translator.pyw")
    try:
        if mode == "install":
            set_enabled(True, entry)
        task = registered_task()
        if not task_enabled(task):
            raise OSError("The Windows logon task is missing or disabled.")
        if not uses_launch_command(task, *launch_command(entry)):
            raise OSError("The logon task points to another location. Enable logon startup from that copy "
                          "or reinstall the task from the desired application directory.")
    except OSError as error:
        raise SystemExit(str(error)) from error
    print(f"Verified Windows logon task: {TASK_NAME}")


if __name__ == "__main__":
    main()
