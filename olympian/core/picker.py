"""The system's own "choose a folder / file" window, opened from the local server for the app's path fields.
Windows: PowerShell + Windows Forms (part of every Windows, no admin, nothing to install); macOS: osascript;
Linux: zenity or kdialog when present."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

_PS = r'''
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
$owner = New-Object System.Windows.Forms.Form -Property @{TopMost = $true; ShowInTaskbar = $false}
$start = $env:OLYMPIAN_PICK_START
if ($env:OLYMPIAN_PICK_KIND -eq 'zip') {
  $d = New-Object System.Windows.Forms.OpenFileDialog
  $d.Filter = 'Zip (*.zip)|*.zip'
  if ($start -and (Test-Path -LiteralPath $start -PathType Container)) { $d.InitialDirectory = $start }
  if ($d.ShowDialog($owner) -eq 'OK') { $d.FileName }
} else {
  $d = New-Object System.Windows.Forms.FolderBrowserDialog
  $d.ShowNewFolderButton = $true
  if ($start -and (Test-Path -LiteralPath $start -PathType Container)) { $d.SelectedPath = $start }
  if ($d.ShowDialog($owner) -eq 'OK') { $d.SelectedPath }
}
'''


def pick(kind: str, start: str = '') -> str | None:
    """A path chosen by the player (kind 'folder' or 'zip'), or None when the window was cancelled.
    Raises OSError('pick_unavailable') when this system has no such window."""
    kind = 'zip' if kind == 'zip' else 'folder'
    start = start if start and os.path.isdir(start) else ''
    if os.name == 'nt':
        env = dict(os.environ, OLYMPIAN_PICK_KIND=kind, OLYMPIAN_PICK_START=start)   # never inside the script text
        cmd = ['powershell', '-NoProfile', '-NonInteractive', '-STA', '-ExecutionPolicy', 'Bypass', '-Command', _PS]
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    elif sys.platform == 'darwin':
        what = 'choose file of type {"zip"}' if kind == 'zip' else 'choose folder'
        cmd, env, flags = ['osascript', '-e', f'POSIX path of ({what})'], None, 0
    elif shutil.which('zenity'):
        cmd = ['zenity', '--file-selection'] + (['--file-filter=*.zip'] if kind == 'zip' else ['--directory'])
        cmd += [f'--filename={start}/'] if start else []
        env, flags = None, 0
    elif shutil.which('kdialog'):
        cmd = ['kdialog'] + (['--getopenfilename', start or '.', '*.zip'] if kind == 'zip'
                             else ['--getexistingdirectory', start or '.'])
        env, flags = None, 0
    else:
        raise OSError('pick_unavailable')
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=1800, env=env, creationflags=flags)
    except (OSError, subprocess.SubprocessError) as e:
        raise OSError('pick_unavailable') from e
    out = r.stdout.decode('utf-8', 'replace').strip().splitlines()
    path = out[-1].strip().lstrip('\ufeff') if out else ''
    if not path:
        return None                                  # cancelled (osascript/zenity exit non-zero, PowerShell prints nothing)
    return path.rstrip('/') if sys.platform == 'darwin' and len(path) > 1 else path
