"""Run PowerShell scripts that drive Microsoft Visio on a Windows machine over SSH.

Office COM automation is not supported in a non-interactive (SSH, service) session, so
the script runs in the logged-on user's desktop session through a scheduled task
(``-LogonType Interactive``): ``ssh`` only copies files, (re)registers the task, starts
it and polls for ``out/done.json``.

Configuration: ``VISIO_SSH=user@host[:port]`` (e.g. ``PC@localhost:2222`` for a VM with a
forwarded port), key-based login, PowerShell as the OpenSSH default shell. Unset ->
:func:`available` is False and Visio tests are skipped.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
REMOTE_ROOT = r"C:\drawio2vsdx"
TASK = "drawio2vsdx-visio"


@dataclass
class Target:
    user_host: str
    port: int = 22

    @classmethod
    def from_env(cls) -> Target | None:
        spec = os.environ.get("VISIO_SSH", "").strip()
        if not spec:
            return None
        if ":" in spec.rsplit("@", 1)[-1]:
            uh, port = spec.rsplit(":", 1)
            return cls(uh, int(port))
        return cls(spec)

    def _ssh_opts(self) -> list[str]:
        return ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=15"]

    def ssh(self, command: str, timeout: float = 120, check: bool = True) -> subprocess.CompletedProcess:
        """Run a PowerShell command. Sent as -EncodedCommand: Windows command-line parsing
        would otherwise eat the quotes inside it."""
        encoded = base64.b64encode(command.encode("utf-16-le")).decode("ascii")
        remote = f"powershell -NoProfile -NonInteractive -EncodedCommand {encoded}"
        cmd = ["ssh", *self._ssh_opts(), "-p", str(self.port), self.user_host, remote]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        if check and res.returncode != 0:
            raise RuntimeError(f"ssh failed ({res.returncode}): {command}\n{res.stderr[-2000:]}")
        return res

    def put(self, local: list[Path], remote_dir: str, timeout: float = 600) -> None:
        dst = f"{self.user_host}:{remote_dir.replace(chr(92), '/')}/"
        subprocess.run(["scp", *self._ssh_opts(), "-q", "-P", str(self.port), *map(str, local), dst], check=True, timeout=timeout)

    def get(self, remote_dir: str, local: Path, timeout: float = 600) -> None:
        local.mkdir(parents=True, exist_ok=True)
        src = f"{self.user_host}:{remote_dir.replace(chr(92), '/')}/*"
        subprocess.run(["scp", *self._ssh_opts(), "-q", "-P", str(self.port), "-r", src, str(local)], check=True, timeout=timeout)


def available(target: Target | None = None) -> bool:
    target = target or Target.from_env()
    if target is None:
        return False
    try:
        return target.ssh("'ok'", timeout=30, check=False).stdout.strip().endswith("ok")
    except (subprocess.TimeoutExpired, OSError):
        return False


def _ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def run_job(
    script: Path,
    files: list[Path],
    params: dict,
    local_out: Path,
    target: Target | None = None,
    timeout: float = 1800,
) -> Path:
    """Copy ``script`` + ``files`` to a fresh job folder, run the script in the user's
    session with ``-JobDir``, wait for ``out/done.json`` and copy ``out`` to ``local_out``.

    ``params`` is written to ``job.json`` (plus ``files``: their names). Returns ``local_out``.
    """
    target = target or Target.from_env()
    if target is None:
        raise RuntimeError("VISIO_SSH is not set")
    job_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    job_dir = f"{REMOTE_ROOT}\\jobs\\{job_id}"
    target.ssh(f"New-Item -ItemType Directory -Force {_ps_quote(job_dir)} | Out-Null")
    job = {**params, "files": [f.name for f in files]}
    local_out.mkdir(parents=True, exist_ok=True)
    job_json = local_out / "job.json"
    job_json.write_text(json.dumps(job, indent=2), encoding="utf-8")
    target.put([script, job_json, *files], job_dir)
    remote_script = f"{job_dir}\\{script.name}"
    arg = f'-NoProfile -ExecutionPolicy Bypass -File "{remote_script}" -JobDir "{job_dir}"'
    register = (
        f"$a = New-ScheduledTaskAction -Execute powershell.exe -Argument {_ps_quote(arg)}; "
        "$p = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited; "
        "$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 4) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries; "
        f"Register-ScheduledTask -TaskName {TASK} -Action $a -Principal $p -Settings $s -Force | Out-Null; "
        f"Start-ScheduledTask -TaskName {TASK}"
    )
    target.ssh(register)
    done = f"{job_dir}\\out\\done.json"
    deadline = time.monotonic() + timeout
    while True:
        res = target.ssh(f"if (Test-Path {_ps_quote(done)}) {{ 'done' }} else {{ 'wait' }}", check=False)
        if res.stdout.strip() == "done":
            break
        if time.monotonic() > deadline:
            target.ssh(f"Stop-ScheduledTask -TaskName {TASK}; Get-Process VISIO -ErrorAction SilentlyContinue | Stop-Process -Force", check=False)
            raise TimeoutError(f"Visio job {job_id} did not finish in {timeout:.0f}s")
        time.sleep(3)
    target.get(f"{job_dir}\\out", local_out)
    target.ssh(f"Remove-Item -Recurse -Force {_ps_quote(job_dir)}", check=False)
    status = json.loads((local_out / "done.json").read_text(encoding="utf-8-sig"))
    if not status.get("ok"):
        raise RuntimeError(f"Visio job failed: {status.get('error')}\n{status.get('at', '')}")
    return local_out


def check_files(vsdx: list[Path], local_out: Path, drag_limit: int = 40, save_copy: bool = True, **kw) -> dict[str, dict]:
    """Run tests/visio/check.ps1 on ``vsdx``; returns {file name: result dict}."""
    names = [f.name for f in vsdx]
    if len(set(names)) != len(names):
        raise ValueError("file names must be unique")
    run_job(HERE / "check.ps1", vsdx, {"drag_limit": drag_limit, "save_copy": save_copy}, local_out, **kw)
    out = {}
    for f in vsdx:
        p = local_out / f"{f.stem}.json"
        out[f.name] = json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {"file": f.name, "missing": True}
    return out


__all__ = ["Target", "available", "check_files", "run_job"]
