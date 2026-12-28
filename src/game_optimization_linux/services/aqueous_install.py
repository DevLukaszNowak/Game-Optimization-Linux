"""Install Aqueous on the host: plan, consent, privileged packages, user source build."""
from __future__ import annotations

from collections import deque
import json
import os
from pathlib import Path
import subprocess
import threading

from . import aqueous, aqueous_install_host, host_distro
from .host_bootstrap import host_home_directory
from .optimization_profiles import _atomic_write

PRIVILEGED = {"arch-install", "arch-deps", "fedora-deps", "debian-deps"}
STEPS = {"pacman-repo": [("system", "arch-install")],
         "update": [("dependencies", None), ("build", "build")],
         "source": [("dependencies", None), ("build", "build")]}


def bridge_directory(environ=os.environ):
    return host_home_directory(environ) / ".local/share/game-optimization-linux/bin"


def ensure_bridge(environ=os.environ):
    directory = bridge_directory(environ)
    for module in (host_distro, aqueous, aqueous_install_host):
        target = directory / Path(module.__file__).name
        if target.is_symlink():
            raise ValueError(f"{target} must not be a symlink")
        source = Path(module.__file__).read_text()
        if not target.exists() or target.read_text() != source:
            _atomic_write(target, source)
    return directory / Path(aqueous_install_host.__file__).name


def host_command(verb, environ=os.environ, *args):
    argv = ["/usr/bin/python3", str(ensure_bridge(environ)), verb, *map(str, args)]
    if verb in PRIVILEGED:
        argv = ["pkexec", *argv]
    return (["flatpak-spawn", "--host", *argv] if environ.get("FLATPAK_ID") else argv)


def result_of(output):
    for line in reversed(output.splitlines()):
        if line.startswith("RESULT "):
            return json.loads(line[len("RESULT "):])
    return {}


def plan(environ=os.environ):
    completed = subprocess.run(host_command("plan", environ), capture_output=True, text=True, timeout=120, check=False)
    value = result_of(completed.stdout)
    if completed.returncode or not value or value.get("error"):
        raise ValueError(value.get("error") or completed.stderr.strip() or "Cannot check how to install Aqueous")
    return value


def remove(environ=os.environ):
    completed = subprocess.run(host_command("remove", environ), capture_output=True, text=True, timeout=120, check=False)
    value = result_of(completed.stdout)
    if completed.returncode or value.get("error"):
        raise ValueError(value.get("error") or completed.stderr.strip() or "Cannot remove Aqueous")
    return value


def versions(environ=os.environ):
    completed = subprocess.run(host_command("versions", environ), capture_output=True, text=True, timeout=30, check=False)
    value = result_of(completed.stdout)
    if completed.returncode or value.get("error"):
        raise ValueError(value.get("error") or completed.stderr.strip() or "Cannot list Aqueous versions")
    return value


def select_version(identifier, environ=os.environ):
    completed = subprocess.run(host_command("select", environ, identifier), capture_output=True, text=True,
                               timeout=30, check=False)
    value = result_of(completed.stdout)
    if completed.returncode or value.get("error"):
        raise ValueError(value.get("error") or completed.stderr.strip() or "Cannot select Aqueous version")
    return value


def log_path(environ=os.environ):
    return host_home_directory(environ) / ".cache/game-optimization-linux/aqueous-install.log"


class InstallJob:
    def __init__(self, *, environ=None, planner=None, popen=subprocess.Popen):
        self.environ = os.environ if environ is None else environ
        self.planner = planner or (lambda: plan(self.environ))
        self.popen = popen
        self.lock = threading.Lock()
        self.process = None
        self.cancelled = False
        self.value = {"state": "idle"}
        self.tail = deque(maxlen=12)
        self.plan, self.planning, self.plan_error = {}, False, ""

    def status(self):
        with self.lock:
            return {**self.value, "logTail": "\n".join(self.tail), "plan": dict(self.plan),
                    "planning": self.planning, "planError": self.plan_error}

    def select(self, identifier):
        return self.refresh_plan(identifier=identifier)

    def refresh_plan(self, *, identifier=None):
        with self.lock:
            if self.planning or self.value.get("state") == "running":
                return False
            self.planning = True

        def run():
            try:
                if identifier is not None:
                    select_version(identifier, self.environ)
                value, error = self.planner(), ""
            except Exception as failure:  # shown in the UI
                value, error = self.plan, str(failure)
            with self.lock:
                self.plan, self.plan_error, self.planning = value, error, False
        threading.Thread(target=run, name="aqueous-plan", daemon=True).start()
        return True

    def _update(self, **values):
        with self.lock:
            self.value.update(values)

    def start(self, values):
        values = dict(values or {})
        if values.get("consent") is not True:
            raise ValueError("Confirm the listed changes before installing Aqueous")
        with self.lock:
            if self.planning or self.value.get("state") == "running":
                return False
            self.cancelled = False
            self.tail.clear()
            self.value = {"state": "running", "phase": "plan", "method": str(values.get("method", "")),
                          "logPath": str(log_path(self.environ)), "error": ""}
        threading.Thread(target=self._run, args=(str(values.get("method", "")),), name="aqueous-install",
                         daemon=True).start()
        return True

    def cancel(self):
        with self.lock:
            self.cancelled = True
            process = self.process
        if process is not None and process.poll() is None:
            process.terminate()
        return True

    def _run(self, method):
        result = {}
        try:
            current = self.planner()
            with self.lock:
                self.plan, self.plan_error = current, ""
            allowed = current.get("canUpdate") if method == "update" else current.get("method") == method
            if not allowed or method not in STEPS:
                raise ValueError("The installation plan changed; review it again before installing")
            path = log_path(self.environ)
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8") as log:
                for phase, verb in STEPS[method]:
                    if phase == "dependencies" and current.get("packages") == []:
                        continue
                    verb = verb or {"dnf": "fedora-deps", "apt": "debian-deps", "pacman": "arch-deps"}[current.get("manager", "")]
                    self._update(phase=phase)
                    result = self._step(verb, log)
                    if result.get("error"):
                        raise ValueError(result["error"])
            # Installed means it starts: never trust a step's exit status alone.
            self._update(phase="verify")
            after = self.planner()
            with self.lock:
                self.plan = after
            if after.get("method") != "installed":
                raise ValueError("The installation finished but Aqueous does not start (" +
                                 str(after.get("reason") or "aqueous -version failed") + "). See " + str(path))
            if method in {"source", "update"} and not after.get("removable"):
                raise ValueError(f"Cannot verify the GameOpti build at {after.get('targetPath', '')}")
            outcome = {"state": "complete", "phase": "done",
                       "result": {**result, "version": result.get("version") or after.get("version", "")}}
        except Exception as error:  # reported to the UI, never raised into Qt
            missing = result.get("pacmanHttp404Files", [])
            if method == "update" and not missing:
                try:
                    refreshed = self.planner()
                except (OSError, ValueError, subprocess.SubprocessError):
                    pass
                else:
                    with self.lock:
                        self.plan = refreshed
            outcome = {"state": "cancelled" if self.cancelled else "failed", "error": str(error),
                       "pacmanHttp404Files": missing}
        with self.lock:
            self.process = None
            self.value.update(outcome)

    def _step(self, verb, log):
        with self.lock:
            if self.cancelled:
                raise ValueError("Cancelled")
            self.process = self.popen(host_command(verb, self.environ), stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, text=True, bufsize=1)
            process = self.process
        output = []
        for line in process.stdout:
            log.write(line); log.flush()
            output.append(line)
            text = line.rstrip("\n")
            if text.startswith("== phase: "):
                self._update(phase=text[len("== phase: "):])
            elif not text.startswith("RESULT "):
                with self.lock:
                    self.tail.append(text[-300:])
        code = process.wait()
        if self.cancelled:
            raise ValueError("Cancelled")
        result = result_of("".join(output))
        if code and not result.get("error"):
            result = {"error": f"{verb} failed with exit status {code}" + (
                " (authorization cancelled or denied)" if verb in PRIVILEGED and code in (126, 127) else "")}
        return result
