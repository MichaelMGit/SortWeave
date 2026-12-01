"""Exported icon opacity and native Windows shortcut creation regressions."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def test_all_exported_icon_sizes_have_no_transparency_holes():
    assets = ROOT / "src/sortweave/assets"
    for name in ("icon.png", "logo.png", "icon.icns"):
        with Image.open(assets / name) as icon:
            assert icon.width == icon.height
            assert icon.convert("RGBA").getchannel("A").getextrema() == (255, 255), name
    with Image.open(assets / "icon.ico") as icon:
        sizes = icon.ico.sizes()
        assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= sizes
        for size in sizes:
            assert icon.ico.getimage(size).convert("RGBA").getchannel("A").getextrema() == (
                255,
                255,
            )


@pytest.mark.skipif(os.name != "nt", reason="Windows shortcut and command interpreter")
@pytest.mark.parametrize("missing_environment", [False, True])
def test_double_click_shortcut_command_handles_spaces_and_reports_failures(
    tmp_path, missing_environment
):
    project = tmp_path / "project with spaces"
    scripts = project / "scripts"
    scripts.mkdir(parents=True)
    shutil.copyfile(
        ROOT / "scripts/create_windows_shortcut.ps1", scripts / "create_windows_shortcut.ps1"
    )
    command = project / "Create SortWeave Shortcut.cmd"
    shutil.copyfile(ROOT / command.name, command)
    (project / "SortWeave.pyw").touch()
    icon = project / "src/sortweave/assets/icon.ico"
    icon.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "src/sortweave/assets/icon.ico", icon)
    python = project / ".venv/Scripts/pythonw.exe"
    if not missing_environment:
        python.parent.mkdir(parents=True)
        python.touch()  # Properties check only; this synthetic target is never executed.
    result = subprocess.run(
        ["cmd.exe", "/d", "/c", str(command)],
        input="\n",
        text=True,
        capture_output=True,
        cwd=tmp_path,
        timeout=30,
    )
    link = project / "SortWeave.lnk"
    if missing_environment:
        assert result.returncode != 0 and not link.exists()
        assert "Shortcut creation failed" in result.stdout
        assert "Required file not found" in result.stderr
    else:
        assert result.returncode == 0, result.stdout + result.stderr
        assert link.is_file() and "Shortcut ready" in result.stdout
        readback = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:SORTWEAVE_TEST_LINK);"
                "@{target=$s.TargetPath;arguments=$s.Arguments;directory=$s.WorkingDirectory;icon=$s.IconLocation}|ConvertTo-Json -Compress",
            ],
            env={**os.environ, "SORTWEAVE_TEST_LINK": str(link)},
            text=True,
            capture_output=True,
            check=True,
            timeout=30,
        )
        values = json.loads(readback.stdout)
        assert Path(values["target"]) == python
        assert values["arguments"] == f'"{project / "SortWeave.pyw"}"'
        assert Path(values["directory"]) == project
        assert values["icon"] == str(icon) + ",0"
