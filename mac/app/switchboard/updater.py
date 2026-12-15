"""In-app updates from GitHub Releases.

The app asks GitHub for the newest release of its repository. When that release's tag
(v1.5.0) is newer than the running version, the page offers it, and "Update now"
downloads the release's source code, hands over to a small script that waits for the
app to quit, puts the new files in place, runs the app's own setup again without
prompts, and opens the new version. If any step fails, the previous files are put
back and the old version opens again. update.log in the app's folder records every
check that failed and every install step.

The same file ships with DeckDrop, Clearflow and Switchboard; each app passes its own
Plan (which files it owns, how it installs, how it starts).
"""
from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"


@dataclass
class Plan:
    """How one app updates itself on this computer.

    items:    paths (relative to the app folder, or absolute) that the update may replace.
              They are copied aside first and put back if the update fails.
    install:  script lines that install the new version. On macOS they run in bash with
              $DIR (app folder), $NEW (unpacked release); on Windows in cmd with %APP%
              (app folder, ending in a backslash), %ROOT% (no backslash) and %NEW%.
              A failed step must call `restore` (bash) or `goto restore` (cmd).
    check:    path (relative to the app folder) that must exist after a good install.
    start:    the line that opens the app afterwards.
    unattended: environment variable set while the setup runs, so it skips its prompts.
    marker:   a file in the unpacked release that proves it is the right download.
    """
    items: list[str]
    install: list[str]
    check: str
    start: str
    unattended: str
    marker: str
    backup_dir: str | None = None   # where to keep the copy of the old version (default: temp folder)


@dataclass
class Release:
    version: str = ""
    tag: str = ""
    notes: str = ""
    page: str = ""
    zip: str = ""

    def public(self) -> dict:
        return {"version": self.version, "tag": self.tag, "notes": self.notes, "page": self.page}


def clean(tag: str) -> str:
    """'v1.5.0' -> '1.5.0'; '1.5-beta' -> '1.5'"""
    t = (tag or "").strip()
    if t[:1] in ("v", "V"):
        t = t[1:]
    for ch in "-+ ":
        i = t.find(ch)
        if i >= 0:
            t = t[:i]
    return t


def compare(a: str, b: str) -> int:
    def parts(s):
        out = []
        for p in clean(s).split("."):
            try:
                out.append(int(p))
            except ValueError:
                out.append(0)
        return out
    x, y = parts(a), parts(b)
    for i in range(max(len(x), len(y))):
        p = x[i] if i < len(x) else 0
        q = y[i] if i < len(y) else 0
        if p != q:
            return -1 if p < q else 1
    return 0


class NoRelease(Exception):
    """GitHub answered 404: the repository has no published release yet, so nothing is newer."""


class Updater:
    def __init__(self, name: str, repo: str, version: str, root: Path | str,
                 plan: Callable[[Path], Plan], can_install: Callable[[], str | None] | None = None):
        self.name = name
        self.repo = repo
        self.version = version
        self.root = Path(root)
        self.plan = plan
        self.can_install = can_install or (lambda: None)
        self.available: Release | None = None
        self.last_checked: float = 0
        self.last_error: str = ""
        self._checking = threading.Lock()
        self._installing = False
        self._report = self._read_pending()

    # ---------- files in the app folder ----------

    @property
    def settings_file(self) -> Path:
        return self.root / "updates.json"

    @property
    def log_file(self) -> Path:
        return self.root / "update.log"

    @property
    def pending_file(self) -> Path:
        return self.root / "update-pending.txt"

    def log(self, line: str) -> None:
        try:
            stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(f"{stamp}  {self.name} {self.version}: {line}\n")
        except OSError:
            pass

    def _settings(self) -> dict:
        try:
            return json.loads(self.settings_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_settings(self, d: dict) -> None:
        try:
            self.settings_file.write_text(json.dumps(d, indent=2), encoding="utf-8")
        except OSError as e:
            self.log(f"could not save updates.json: {e}")

    @property
    def auto(self) -> bool:
        return self._settings().get("check_for_updates", True) is not False

    def set_auto(self, on: bool) -> dict:
        d = self._settings()
        d["check_for_updates"] = bool(on)
        self._save_settings(d)
        return self.state()

    def _read_pending(self) -> dict | None:
        """After a restart: did the update go in?"""
        try:
            want = self.pending_file.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        try:
            self.pending_file.unlink()
        except OSError:
            pass
        ok = compare(self.version, want) >= 0
        if not ok:
            self.log(f"the update to {want} did not finish; {self.version} is still installed")
        return {"ok": ok, "wanted": want, "version": self.version}

    # ---------- talking to GitHub ----------

    def _get(self, url: str, accept: str = "application/vnd.github+json", timeout: int = 30) -> bytes:
        agent = f"{self.name}-Updater"
        if MAC:
            # Apple's curl uses the Mac's own certificates; python.org's Python on a Mac may have none.
            r = subprocess.run(["/usr/bin/curl", "-sS", "-L", "--max-time", str(timeout), "-A", agent,
                                "-H", f"Accept: {accept}", "-w", "\n%{http_code}", url],
                               capture_output=True)
            if r.returncode != 0:
                raise OSError(r.stderr.decode("utf-8", "replace").strip() or f"curl failed ({r.returncode})")
            body, _, code = r.stdout.rpartition(b"\n")
            status = int(code or b"0")
            if status == 404:
                raise NoRelease()
            if status != 200:
                raise OSError(f"HTTP {status}")
            return body
        req = urllib.request.Request(url, headers={"User-Agent": agent, "Accept": accept})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise NoRelease() from None
            raise OSError(f"HTTP {e.code}") from None

    def latest(self) -> Release | None:
        try:
            data = json.loads(self._get(f"https://api.github.com/repos/{self.repo}/releases/latest").decode("utf-8"))
        except NoRelease:
            return None
        r = Release(tag=data.get("tag_name") or "", notes=data.get("body") or "",
                    page=data.get("html_url") or "", zip=data.get("zipball_url") or "")
        r.version = clean(r.tag)
        if not r.version or not r.zip:
            raise OSError("the latest release has no version or source")
        return r

    def check(self) -> dict:
        """Ask GitHub once. Returns the state, with 'result' = newer | current | error."""
        if not self._checking.acquire(blocking=False):
            return dict(self.state(), result="busy")
        try:
            try:
                r = self.latest()
            except Exception as e:  # network, GitHub, JSON
                self.last_error = str(e) or e.__class__.__name__
                self.log(f"check failed: {self.last_error}")
                return dict(self.state(), result="error")
            self.last_error = ""
            self.last_checked = time.time()
            self.available = r if r and compare(r.version, self.version) > 0 else None
            return dict(self.state(), result="newer" if self.available else "current")
        finally:
            self._checking.release()

    def state(self) -> dict:
        report, self._report = self._report, None
        why_not = self.can_install()
        return {
            "name": self.name,
            "version": self.version,
            "repo": self.repo,
            "auto": self.auto,
            "available": self.available.public() if self.available else None,
            "last_checked": self.last_checked,
            "error": self.last_error,
            "can_install": why_not is None,
            "why_not": why_not or "",
            "report": report,
            "installing": self._installing,
            "platform": "windows" if WIN else "mac" if MAC else "other",
        }

    # ---------- installing ----------

    def install(self) -> dict:
        """Download and unpack the release, write the installer script and start it.
        On success the caller quits the app; the script waits for that."""
        r = self.available
        if not r:
            return {"error": f"There is no newer version of {self.name} to install."}
        why_not = self.can_install()
        if why_not:
            return {"error": why_not}
        try:
            probe = self.root / ".write-test"
            probe.write_text("x")
            probe.unlink()
        except OSError:
            return {"error": f"{self.name} can't write to its folder ({self.root}). Update by hand this time."}
        if self._installing:
            return {"error": "The update is already being installed."}
        self._installing = True
        try:
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            work = Path(tempfile.gettempdir()) / f"{self.name}-update-{r.version}-{stamp}"
            work.mkdir(parents=True, exist_ok=True)
            zpath = work / "source.zip"
            zpath.write_bytes(self._get(r.zip, accept="application/octet-stream", timeout=300))
            src = work / "src"
            with zipfile.ZipFile(zpath) as z:
                z.extractall(src)
            plan = None
            new = None
            for top in src.iterdir():
                if top.is_dir():
                    p = self.plan(top)
                    if (top / p.marker).exists():
                        new, plan = top, p
                        break
            if not plan:
                raise OSError("the download doesn't look like " + self.name)
            bak = Path(plan.backup_dir) / f"{self.name} {self.version} before {r.version} {stamp}" if plan.backup_dir else work / "backup"
            script = work / ("update.cmd" if WIN else "update.sh")
            text = (self._cmd if WIN else self._bash)(plan, new, bak)
            script.write_text(text, encoding="utf-8", newline="\r\n" if WIN else "\n")
            self.pending_file.write_text(r.version, encoding="utf-8")
            self.log(f"downloaded {r.tag} to {work}")
            self._launch(script)
            self.log("installer started; quitting")
            return {"ok": True}
        except Exception as e:
            self._installing = False
            try:
                self.pending_file.unlink()
            except OSError:
                pass
            self.log(f"install failed: {e}")
            return {"error": f"The update didn't download ({e}). Nothing was changed. Try again later."}

    def _launch(self, script: Path) -> None:
        if WIN:
            flags = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
            args = ["cmd.exe", "/d", "/c", str(script)]
            try:
                subprocess.Popen(args, creationflags=flags | 0x01000000, close_fds=True,  # | CREATE_BREAKAWAY_FROM_JOB
                                 cwd=str(script.parent), stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                subprocess.Popen(args, creationflags=flags, close_fds=True, cwd=str(script.parent),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(["/bin/bash", str(script)], start_new_session=True, close_fds=True,
                             cwd=str(script.parent), stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _abs(self, item: str) -> str:
        return item if os.path.isabs(item) else str(self.root / item)

    def _bash(self, plan: Plan, new: Path, bak: Path) -> str:
        def q(s) -> str:
            return "'" + str(s).replace("'", "'\\''") + "'"
        pid = os.getpid()
        save, back = [], []
        for i, item in enumerate(plan.items):
            p = q(self._abs(item))
            save.append(f"[ -e {p} ] && cp -Rp {p} \"$BAK/{i}\"")
            back.append(f"  if [ -e \"$BAK/{i}\" ]; then rm -rf {p}; cp -Rp \"$BAK/{i}\" {p}; fi")
        return "\n".join([
            "#!/bin/bash",
            f"# {self.name} updater: waits for {self.name} to quit, installs the new version, opens it.",
            f"DIR={q(self.root)}",
            f"NEW={q(new)}",
            f"BAK={q(bak)}",
            'export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"',
            'exec >>"$DIR/update.log" 2>&1',
            "say() { echo \"$(date '+%Y-%m-%d %H:%M:%S')  installer: $1\"; }",
            f"say 'waiting for {self.name} to quit'",
            "n=0",
            f"while kill -0 {pid} 2>/dev/null; do",
            f"  n=$((n+1)); [ $n -ge 60 ] && kill -9 {pid} 2>/dev/null",
            "  sleep 0.5",
            "done",
            "say \"keeping a copy of the current version in $BAK\"",
            'mkdir -p "$BAK"',
            *save,
            "restore() {",
            "  say 'the update failed, putting the previous version back'",
            *back,
            "  " + plan.start,
            "  exit 1",
            "}",
            f"export {plan.unattended}=1",
            "say 'installing'",
            *plan.install,
            f"[ -e \"$DIR/{plan.check}\" ] || restore",
            "say 'done, opening the new version'",
            plan.start,
            "exit 0",
            "",
        ])

    def _cmd(self, plan: Plan, new: Path, bak: Path) -> str:
        pid = os.getpid()
        root = str(self.root).rstrip("\\/")
        save, back = [], []
        for i, item in enumerate(plan.items):
            p = self._abs(item).rstrip("\\/")
            if os.path.isdir(p):
                save.append(f'if exist "{p}\\" robocopy "{p}" "%BAK%\\{i}" /E /NFL /NDL /NJH /NJS /NP >nul')
                back.append(f'if exist "%BAK%\\{i}\\" robocopy "%BAK%\\{i}" "{p}" /MIR /NFL /NDL /NJH /NJS /NP >nul')
            elif os.path.isfile(p):
                save.append(f'copy /y "{p}" "%BAK%\\{i}" >nul')
                back.append(f'if exist "%BAK%\\{i}" copy /y "%BAK%\\{i}" "{p}" >nul')
        return "\r\n".join([
            "@echo off",
            "setlocal",
            f'set "ROOT={root}"',
            f'set "APP={root}\\"',
            f'set "NEW={new}"',
            f'set "BAK={bak}"',
            'call :main >> "%APP%update.log" 2>&1',
            "exit /b",
            "",
            ":main",
            f"echo %date% %time%  installer: waiting for {self.name} to quit",
            "set /a n=0",
            ":wait",
            f'tasklist /FI "PID eq {pid}" /NH 2>nul | find " {pid} " >nul',
            "if errorlevel 1 goto gone",
            "set /a n+=1",
            f"if %n% GEQ 30 taskkill /PID {pid} /F >nul 2>&1",
            "ping -n 2 127.0.0.1 >nul",
            "goto wait",
            ":gone",
            "echo keeping a copy of the current version in %BAK%",
            'mkdir "%BAK%" 2>nul',
            *save,
            f"set {plan.unattended}=1",
            "echo installing",
            *plan.install,
            f'if not exist "%APP%{plan.check}" goto restore',
            "echo %date% %time%  installer: done, opening the new version",
            plan.start,
            "exit /b 0",
            "",
            ":restore",
            "echo %date% %time%  installer: the update failed, putting the previous version back",
            *back,
            plan.start,
            "exit /b 1",
            "",
        ])


def quit_soon(close: Callable[[], None], delay: float = 0.6) -> None:
    """Close the app's window shortly after the page got its answer, and make sure the
    process ends, so the installer can go ahead."""
    def go():
        time.sleep(delay)
        try:
            close()
        except Exception:
            pass
        time.sleep(4)
        os._exit(0)
    threading.Thread(target=go, daemon=True).start()
