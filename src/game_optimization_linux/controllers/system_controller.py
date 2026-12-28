from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from ..models import SystemInfo
from ..services.system_diagnostics import (
    build_public_system_diagnostics,
    format_public_system_diagnostics,
)
from .presenters import qml_value, system_info_to_qml

if TYPE_CHECKING:
    from .app_controller import AppController

logger = logging.getLogger(__name__)


class SystemController:
    def __init__(self, app: AppController) -> None:
        self._app = app

    def _reload_system_info(self, *, emit_signal: bool = True) -> None:
        try:
            system_info = self._app._read_system_info()
            if not self._app._demo_mode:
                try:
                    detected_filesystems = self._app._read_filesystems()
                except Exception as error:
                    logger.warning("Could not enumerate mounted filesystems: %s", error)
                    detected_filesystems = ()
                if detected_filesystems:
                    system_info = replace(
                        system_info,
                        filesystems=tuple(detected_filesystems),
                    )
            self._app._system_info = system_info_to_qml(system_info)
        except Exception as error:
            logger.exception("Could not load system information: %s", error)
            self._app._system_info = {
                "distribution": "Unknown",
                "kernel": "Unknown",
                "desktopEnvironment": "Unknown",
                "sessionType": "Unknown",
                "cpu": "Unknown",
                "gpu": "Unknown",
                "gpuDriver": "Unknown",
                "capabilities": {},
                "demo": self._app._demo_mode,
                "error": "System information is temporarily unavailable",
            }
            self._app._deferred_toasts.append(
                ("System information is temporarily unavailable", "warning")
            )
        self._app._add_compression_system_info()
        self._app._add_steam_system_info()
        self._add_public_diagnostics()
        if emit_signal:
            self._app.systemInfoChanged.emit()

    def _add_public_diagnostics(self) -> None:
        diagnostics = build_public_system_diagnostics(self._app._system_info)
        self._app._system_info["runtimeDiagnostics"] = diagnostics
        self._app._system_info["runtimeDiagnosticsText"] = (
            format_public_system_diagnostics(diagnostics)
        )

    def copy_public_diagnostics(self) -> bool:
        text = str(self._app._system_info.get("runtimeDiagnosticsText") or "").strip()
        if not text:
            return False
        try:
            from PySide6.QtGui import QGuiApplication

            # Guard on capability, not just on None.  QGuiApplication.instance()
            # returns whatever QCoreApplication subclass exists, so a bare
            # QCoreApplication satisfies "is not None" while having no GUI layer.
            # The static QGuiApplication.clipboard() would then dereference that
            # missing layer and take the process down with SIGSEGV inside
            # QClipboard::setMimeData.  A segfault cannot be caught by
            # "except Exception", so the block below is false reassurance unless
            # the application type is checked first.
            application = QGuiApplication.instance()
            if not isinstance(application, QGuiApplication):
                logger.warning(
                    "Could not copy public system diagnostics: the clipboard "
                    "requires a GUI application"
                )
                return False
            clipboard = QGuiApplication.clipboard()
            if clipboard is None:
                return False
            clipboard.setText(text)
        except Exception as error:
            logger.warning("Could not copy public system diagnostics: %s", error)
            return False
        return True

    def _add_compression_system_info(self) -> None:
        service = self._app._compression_service
        if service is None:
            capabilities = {
                "btrfsAvailable": False,
                "compsizeAvailable": False,
                "propertySupported": False,
                "recompressionSupported": False,
                "levelSupported": False,
                "compressionAvailable": False,
                "activeJobs": 0,
                "lastError": "",
                "message": "Real compression is unavailable in this mode",
            }
        else:
            try:
                raw = service.capabilities().to_dict()
            except Exception as error:
                logger.warning("Could not inspect Btrfs capabilities: %s", error)
                raw = {
                    "btrfs_available": False,
                    "compsize_available": False,
                    "property_supported": False,
                    "recompression_supported": False,
                    "level_supported": False,
                    "compression_available": False,
                    "message": str(error),
                }
            capabilities = {
                **cast(dict[str, Any], qml_value(raw)),
                "btrfsAvailable": raw.get("btrfs_available") is True,
                "btrfsVersion": str(raw.get("btrfs_version") or ""),
                "compsizeAvailable": raw.get("compsize_available") is True,
                "compsizeVersion": str(raw.get("compsize_version") or ""),
                "propertySupported": raw.get("property_supported") is True,
                "recompressionSupported": raw.get("recompression_supported") is True,
                "levelSupported": raw.get("level_supported") is True,
                "compressionAvailable": raw.get("compression_available") is True,
                "activeJobs": len(service.active_game_ids()),
                "lastError": str(service.last_error),
                "message": str(raw.get("message", "")),
            }
        info = self._app._system_info
        details = info.setdefault("capabilityDetails", {})
        info["capability_details"] = details
        statuses = info.setdefault("capabilities", {})
        for key, label in (("btrfs", "Btrfs tools"), ("compsize", "compsize")):
            row = details.get(label) or {}
            if "available" in row:
                available = row["available"] is True
                version = row.get("version")
            elif service is not None:
                available = capabilities[key + "Available"]
                version = capabilities[key + "Version"]
            else:
                available = statuses.get(label) == "Available"
                version = ""
            version = str(version or "") if available else ""
            if "available" in row:
                capabilities["host" + key.capitalize() + "Available"] = available
                capabilities["host" + key.capitalize() + "Version"] = version
            capabilities[key + "Available"] = capabilities[key + "_available"] = available
            capabilities[key + "Version"] = capabilities[key + "_version"] = version
            statuses[label] = "Available" if available else "Missing"
            details[label] = {**row, "available": available, "version": version}
        if not capabilities["btrfsAvailable"]:
            for name in ("property", "recompression", "level"):
                capabilities[name + "Supported"] = capabilities[name + "_supported"] = False
            capabilities["compressionAvailable"] = capabilities["compression_available"] = False
        host = self._app._host_service
        if host is not None:
            capabilities["measurementSource"] = (
                "optional_host_component" if host.measurement_available else "unavailable"
            )
            capabilities["hostComponentInstalled"] = host.installed
        self._app._system_info["compressionCapabilities"] = capabilities
        self._app._system_info["compression_capabilities"] = capabilities

    def _add_steam_system_info(self) -> None:
        details = self._app._system_info.get("capabilityDetails")
        steam = details.get("Steam") if isinstance(details, Mapping) else None
        steam_map = dict(steam) if isinstance(steam, Mapping) else {}
        executable_detected = steam_map.get("available") is True
        steam_type = str(steam_map.get("steam_type") or "unavailable")
        host_launch = steam_map.get("host_launch_available") is True
        self._app._system_info.update(
            {
                "steamLibraryDetected": bool(self._app._steam_found),
                "steam_library_detected": bool(self._app._steam_found),
                "steamExecutableDetected": executable_detected,
                "steam_executable_detected": executable_detected,
                "steamType": steam_type,
                "steam_type": steam_type,
                "hostLaunchAvailable": host_launch,
                "host_launch_available": host_launch,
            }
        )

    def _read_system_info(self) -> SystemInfo:
        for method_name in ("get_system_info", "inspect", "detect", "collect"):
            method = getattr(self._app._system_provider, method_name, None)
            if callable(method):
                return cast(SystemInfo, method())
        raise AttributeError("system provider does not expose an inspection method")

    def _read_filesystems(self) -> Sequence[Any]:
        provider = self._app._filesystem_provider
        method = getattr(provider, "list_filesystems", None)
        if not callable(method):
            return ()

        probe_paths: dict[str, Path] = {}
        for path in (
            *self._app._settings_model.library_directories,
            *self._app._settings_model.steam_installation_directories,
            *(game.install_path for game in self._app._domain_games.values()),
            *(
                game.library_path
                for game in self._app._domain_games.values()
                if game.library_path is not None
            ),
        ):
            normalized_path = os.path.normpath(os.path.abspath(os.fspath(path)))
            probe_paths[normalized_path] = Path(path)

        try:
            return cast(
                Sequence[Any],
                method(
                    game_paths=tuple(probe_paths.values()),
                    show_system_mounts=self._app._show_system_mounts,
                ),
            )
        except TypeError:
            # Preserve compatibility with third-party read-only providers that
            # implemented the original no-argument protocol.
            return cast(Sequence[Any], method())
