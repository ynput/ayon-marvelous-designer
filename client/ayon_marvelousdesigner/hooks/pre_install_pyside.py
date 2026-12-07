"""Pre-launch hook for installing Qt bindings in Marvelous Designer.

This module provides:
InstallQtBinding: Pre-launch hook that installs PySide6 to MD's
  Python environment to enable Qt-based functionality.
"""
from __future__ import annotations

import ctypes
import json
import os
import platform
import plistlib
import re
import shutil
import struct
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import ClassVar

from ayon_applications import LaunchTypes, PreLaunchHook

_DEFAULT_PYSIDE6_VERSION = "6.10.1"
# Must stay in dependency order: shiboken6 first, then PySide6 core.
_PYSIDE6_PACKAGES = [
    "shiboken6",
    "PySide6",
    "PySide6-Essentials",
    "PySide6-Addons",
]
_PYSIDE6_NORMALIZED_PACKAGES = tuple(
    pkg.lower().replace("-", "_") for pkg in _PYSIDE6_PACKAGES
)
_PYSIDE6_TOP_DIRS = ("PySide6", "shiboken6")
_VERSION_RE = re.compile(r"(\d+\.\d+\.\d+)")
_LINUX_QT_RE = re.compile(r"libQt6Core\.so\.(\d+\.\d+\.\d+)$")


class InstallQtBinding(PreLaunchHook):
    """Install Qt binding to Marvelous Designer's Python packages."""

    app_groups: ClassVar = {"marvelousdesigner"}
    order = 11
    launch_types: ClassVar = {LaunchTypes.local}

    def execute(self) -> None:
        """Execute the pre-launch hook to install PySide6."""
        try:
            self._execute()
        except Exception:
            self.log.warning(
                "Failed to install PySide6 for Marvelous Designer.",
                exc_info=True,
            )

    def _execute(self) -> None:
        md_setting = (
            self.data.get("project_settings", {})
            .get("marvelous_designer", {})
        )
        prelaunch_settings = md_setting.get("prelaunch_settings", {})
        if not prelaunch_settings.get("install_qt_binding", True):
            self.log.info(
                "Skipping PySide6 installation (disabled in settings)."
            )
            return

        qt_binding_dir = self._validate_qt_binding_dir(
            prelaunch_settings.get("qt_binding_dir", "")
        )
        if qt_binding_dir is None:
            return

        version = self.resolve_pyside6_version(prelaunch_settings)
        if self.extract_wheels(qt_binding_dir, version):
            self.log.info("PySide6 %s is ready.", version)
            self.launch_context.env["QtDir"] = qt_binding_dir.as_posix()
            plugin_dir = self._find_plugins_dir(qt_binding_dir)
            if plugin_dir is not None:
                self.launch_context.env["QT_PLUGIN_PATH"] = (
                    plugin_dir.as_posix()
                )

    def _validate_qt_binding_dir(
        self,
        raw_dir: str | dict,
        platform_name: str | None = None,
    ) -> Path | None:
        """Resolve and validate platform-specific qt_binding_dir."""
        if isinstance(raw_dir, dict):
            plat = (platform_name or platform.system()).lower()
            raw_value = raw_dir.get(plat, "")
        elif isinstance(raw_dir, str):
            raw_value = raw_dir
        else:
            raw_value = ""

        cleaned = raw_value.strip() if isinstance(raw_value, str) else ""
        if not cleaned:
            self.log.warning(
                "Qt binding directory is empty; skipping PySide6 install."
            )
            return None

        expanded = os.path.expanduser(os.path.expandvars(cleaned))
        qt_binding_dir = Path(expanded)
        if not qt_binding_dir.is_absolute():
            self.log.warning(
                "Qt binding directory '%s' must be an absolute path; "
                "skipping.",
                qt_binding_dir,
            )
            return None

        if not qt_binding_dir.is_dir():
            self.log.warning(
                "Qt binding directory '%s' does not exist; skipping.",
                qt_binding_dir,
            )
            return None

        return qt_binding_dir

    def resolve_pyside6_version(self, prelaunch_settings: dict) -> str:
        """Determine PySide6 version from override, MD Qt, or fallback.

        Args:
            prelaunch_settings (dict): Addon prelaunch settings dictionary.

        Returns:
            str: Target PySide6 version string.
        """
        override = prelaunch_settings.get("pyside6_version", "")
        if isinstance(override, str) and override.strip():
            version = override.strip()
            self.log.info(
                "Using configured PySide6 version override: %s", version
            )
            return version

        detected = self._detect_qt_version()
        if detected:
            self.log.info(
                "Detected Marvelous Designer Qt version: %s", detected
            )
            return detected

        self.log.warning(
            "Could not detect Marvelous Designer Qt version; "
            "falling back to PySide6 %s.",
            _DEFAULT_PYSIDE6_VERSION,
        )
        return _DEFAULT_PYSIDE6_VERSION

    def _detect_qt_version(self) -> str | None:
        """Probe Qt6Core version next to the launching MD executable."""
        executable = getattr(self.launch_context, "executable", None)
        if not executable:
            return None

        exe_path = Path(str(executable))
        if sys.platform.startswith("win"):
            return self._read_windows_dll_version(
                exe_path.parent / "Qt6Core.dll"
            )
        if sys.platform == "darwin":
            return self._read_macos_qt_version(exe_path)
        if sys.platform.startswith("linux"):
            return self._read_linux_qt_version(exe_path)
        return None

    @staticmethod
    def _read_windows_dll_version(dll_path: Path) -> str | None:
        """Read major.minor.patch from Windows Qt6Core.dll version info."""
        windll = getattr(ctypes, "windll", None)
        if windll is None or not dll_path.is_file():
            return None

        try:
            version_dll = windll.version
            path_str = str(dll_path)
            size = version_dll.GetFileVersionInfoSizeW(path_str, None)
            if not size:
                return None

            buf = ctypes.create_string_buffer(size)
            if not version_dll.GetFileVersionInfoW(path_str, 0, size, buf):
                return None

            val_ptr = ctypes.c_void_p()
            val_len = ctypes.c_uint()
            if not version_dll.VerQueryValueW(
                buf, "\\", ctypes.byref(val_ptr), ctypes.byref(val_len)
            ):
                return None

            if not val_ptr.value or val_len.value < 24:
                return None

            fixed_info = ctypes.string_at(val_ptr.value, 24)
            _, _, file_ms, file_ls, prod_ms, prod_ls = struct.unpack(
                "<6I", fixed_info
            )
            ver_ms, ver_ls = (
                (prod_ms, prod_ls)
                if (prod_ms or prod_ls)
                else (file_ms, file_ls)
            )
        except OSError:
            return None

        major = (ver_ms >> 16) & 0xFFFF
        minor = ver_ms & 0xFFFF
        patch = (ver_ls >> 16) & 0xFFFF
        return f"{major}.{minor}.{patch}"

    @staticmethod
    def _read_macos_qt_version(exe_path: Path) -> str | None:
        """Read major.minor.patch from QtCore/Qt6Core.framework Info.plist."""
        contents_dir: Path | None = None
        if exe_path.suffix == ".app":
            contents_dir = exe_path / "Contents"
        else:
            for parent in exe_path.parents:
                if parent.suffix == ".app":
                    contents_dir = parent / "Contents"
                    break
        if contents_dir is None:
            contents_dir = exe_path.parent.parent

        frameworks_dir = contents_dir / "Frameworks"
        plist_candidates = []
        for framework_name in ("QtCore.framework", "Qt6Core.framework"):
            framework_dir = frameworks_dir / framework_name
            plist_candidates.extend(
                [
                    framework_dir / "Resources" / "Info.plist",
                    (
                        framework_dir
                        / "Versions"
                        / "Current"
                        / "Resources"
                        / "Info.plist"
                    ),
                    (
                        framework_dir
                        / "Versions"
                        / "A"
                        / "Resources"
                        / "Info.plist"
                    ),
                ]
            )

        for plist_path in plist_candidates:
            if not plist_path.is_file():
                continue
            try:
                plist_data = plistlib.loads(plist_path.read_bytes())
            except (OSError, plistlib.InvalidFileException):
                continue
            for key in ("CFBundleShortVersionString", "CFBundleVersion"):
                raw = str(plist_data.get(key, ""))
                match = _VERSION_RE.search(raw)
                if match:
                    return match.group(1)
        return None

    @staticmethod
    def _read_linux_qt_version(exe_path: Path) -> str | None:
        """Read major.minor.patch from libQt6Core.so.X.Y.Z next to MD."""
        install_dir = (
            exe_path.resolve().parent
            if exe_path.exists()
            else exe_path.parent
        )
        search_dirs = (
            install_dir,
            install_dir / "lib",
            install_dir / "lib64",
            install_dir.parent / "lib",
            install_dir.parent / "lib64",
        )
        for search_dir in search_dirs:
            if not search_dir.is_dir():
                continue
            for entry in sorted(search_dir.glob("libQt6Core.so*")):
                candidates = [entry.name]
                if entry.is_symlink():
                    candidates.append(entry.resolve().name)
                for candidate in candidates:
                    match = _LINUX_QT_RE.search(candidate)
                    if match:
                        return match.group(1)
        return None

    def extract_wheels(
        self,
        qt_binding_dir: Path,
        version: str = _DEFAULT_PYSIDE6_VERSION,
    ) -> bool:
        """Download PySide6 wheels from PyPI to a temp dir and extract them.

        Args:
            qt_binding_dir (Path): Directory to extract wheel contents into.
            version (str): Exact PySide6 version to install.

        Returns:
            bool: True if compatible PySide6 is present and verified,
                False otherwise.
        """
        has_different_version = self._has_different_pyside_version(
            qt_binding_dir, version
        )
        if has_different_version:
            packages_to_install = list(_PYSIDE6_PACKAGES)
        else:
            packages_to_install = [
                package
                for package in _PYSIDE6_PACKAGES
                if not self._is_package_extracted(
                    qt_binding_dir, package, version
                )
            ]

        if not packages_to_install:
            if self._verify_extraction(qt_binding_dir):
                self.log.info(
                    "PySide6==%s already extracted and verified, skipping.",
                    version,
                )
                return True
            self.log.warning(
                "PySide6==%s dist-info found but binaries are incomplete; "
                "re-extracting.",
                version,
            )
            packages_to_install = list(_PYSIDE6_PACKAGES)

        tmp_dir = Path(tempfile.mkdtemp(prefix="ayon_pyside6_"))
        try:
            downloaded: list[tuple[Path, str]] = []
            for package in packages_to_install:
                self.log.info(
                    "Resolving compatible wheel for %s==%s ...",
                    package,
                    version,
                )
                wheel_path, wheel_filename = self._download_wheel_from_pypi(
                    package, version, tmp_dir
                )
                downloaded.append((wheel_path, wheel_filename))

            if has_different_version:
                self.log.info(
                    "Removing previously extracted PySide6 before installing "
                    "%s.",
                    version,
                )
                self._remove_existing_pyside(qt_binding_dir)

            for wheel_path, wheel_filename in downloaded:
                self._extract_wheel(wheel_path, qt_binding_dir)
                self.log.info("Extracted %s", wheel_filename)

            if not self._verify_extraction(qt_binding_dir):
                self.log.warning(
                    "PySide6 extraction completed but QtCore or plugins "
                    "directory is missing in '%s'.",
                    qt_binding_dir,
                )
                return False
        except Exception as error:
            self.log.warning(
                'Failed to download/extract wheels: "%s".',
                error,
                exc_info=True,
            )
            return False
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        return True

    @staticmethod
    def _extract_wheel(wheel_path: Path, dest_dir: Path) -> None:
        """Extract wheel archive and restore Unix permissions on POSIX."""
        with zipfile.ZipFile(wheel_path, "r") as zip_ref:
            zip_ref.extractall(dest_dir)
            if not sys.platform.startswith("win"):
                for info in zip_ref.infolist():
                    if info.is_dir():
                        continue
                    unix_mode = info.external_attr >> 16
                    if unix_mode:
                        extracted = dest_dir / info.filename
                        if extracted.exists():
                            os.chmod(extracted, unix_mode & 0o777)

    @staticmethod
    def _is_package_extracted(
        qt_binding_dir: Path, package: str, version: str
    ) -> bool:
        """Return whether a package/version appears to already be extracted."""
        normalized = package.lower().replace("-", "_")
        dist_info_name = f"{normalized}-{version}.dist-info"

        for path in qt_binding_dir.glob("*.dist-info"):
            if path.name.lower() == dist_info_name:
                return True

        return False

    @staticmethod
    def _has_different_pyside_version(
        qt_binding_dir: Path, target_version: str
    ) -> bool:
        """Return True if any installed PySide6/shiboken6 version differs."""
        target_lower = target_version.lower()
        for path in qt_binding_dir.glob("*.dist-info"):
            name_lower = path.name.lower()
            for pkg in _PYSIDE6_NORMALIZED_PACKAGES:
                prefix = f"{pkg}-"
                if name_lower.startswith(prefix) and name_lower.endswith(
                    ".dist-info"
                ):
                    installed_ver = name_lower[
                        len(prefix) : -len(".dist-info")
                    ]
                    if installed_ver != target_lower:
                        return True
        return False

    @staticmethod
    def _remove_existing_pyside(qt_binding_dir: Path) -> None:
        """Remove existing PySide6/shiboken6 packages and dist-info dirs."""
        for dir_name in _PYSIDE6_TOP_DIRS:
            target = qt_binding_dir / dir_name
            if target.exists():
                shutil.rmtree(target)

        for path in qt_binding_dir.glob("*.dist-info"):
            name_lower = path.name.lower()
            if any(
                name_lower.startswith(f"{pkg}-")
                for pkg in _PYSIDE6_NORMALIZED_PACKAGES
            ):
                shutil.rmtree(path)

    @staticmethod
    def _find_plugins_dir(qt_binding_dir: Path) -> Path | None:
        """Locate extracted PySide6 Qt plugins directory across platforms."""
        pyside_dir = qt_binding_dir / "PySide6"
        for candidate in (
            pyside_dir / "plugins",
            pyside_dir / "Qt" / "plugins",
        ):
            if candidate.is_dir():
                return candidate
        return None

    @staticmethod
    def _verify_extraction(qt_binding_dir: Path) -> bool:
        """Verify PySide6 QtCore extension module and plugins exist."""
        pyside_dir = qt_binding_dir / "PySide6"
        if not pyside_dir.is_dir():
            return False
        if InstallQtBinding._find_plugins_dir(qt_binding_dir) is None:
            return False

        return any(
            path.is_file() and path.suffix.lower() in {".pyd", ".so"}
            for path in pyside_dir.glob("QtCore.*")
        )

    @staticmethod
    def _download_wheel_from_pypi(
        package: str, version: str, dest_dir: Path
    ) -> tuple[Path, str]:
        """Download a compatible wheel from PyPI using the JSON API."""
        api_url = f"https://pypi.org/pypi/{package}/{version}/json"
        with urllib.request.urlopen(api_url, timeout=60) as resp:
            data = json.loads(resp.read())
        wheel_url_info = InstallQtBinding._select_compatible_wheel_url(
            package, version, data.get("urls", [])
        )
        wheel_filename = wheel_url_info["filename"]
        dest = dest_dir / wheel_filename
        urllib.request.urlretrieve(wheel_url_info["url"], dest)  # noqa: S310
        return dest, wheel_filename

    @staticmethod
    def _select_compatible_wheel_url(
        package: str,
        version: str,
        urls: list[dict],
        platform_key: str | None = None,
        machine: str | None = None,
    ) -> dict:
        """Pick the best matching wheel entry for the current OS/arch.

        Args:
            package (str): PyPI package name.
            version (str): Exact version string.
            urls (list[dict]): List of URL info dicts from PyPI JSON API.
            platform_key (str | None): Platform override (for testing).
            machine (str | None): Machine arch override (for testing).

        Returns:
            dict: The URL info dict for the best matching wheel.

        Raises:
            FileNotFoundError: If no compatible wheel is found.
        """
        normalized_package = package.lower().replace("-", "_")
        prefix = f"{normalized_package}-{version}-"

        candidates = [
            url_info
            for url_info in urls
            if url_info.get("packagetype") == "bdist_wheel"
            and url_info.get("filename", "").lower().startswith(prefix)
            and url_info.get("filename", "").lower().endswith(".whl")
        ]

        if not candidates:
            msg = (
                f"No wheel candidates found for "
                f"{package}=={version} on PyPI"
            )
            raise FileNotFoundError(msg)

        resolved_platform = platform_key or sys.platform
        resolved_machine = (
            machine.lower()
            if machine is not None
            else platform.machine().lower()
        )

        best = max(
            candidates,
            key=lambda url_info: InstallQtBinding._score_wheel_filename(
                url_info["filename"], resolved_platform, resolved_machine
            ),
        )
        best_score = InstallQtBinding._score_wheel_filename(
            best["filename"], resolved_platform, resolved_machine
        )
        if best_score == 0:
            available = ", ".join(
                url_info["filename"] for url_info in candidates
            )
            msg = (
                f"No compatible wheel found for {package}=={version} on "
                f"platform={resolved_platform}, arch={resolved_machine}. "
                f"Available: {available}"
            )
            raise FileNotFoundError(msg)

        return best

    @staticmethod
    def _score_wheel_filename(
        filename: str, platform_key: str, machine: str
    ) -> int:
        """Score a wheel filename for OS and architecture compatibility.

        Returns 0 if the wheel does not match both OS and architecture.

        Raises:
            RuntimeError: If the platform is unsupported.
        """
        lowered = filename.lower()
        is_arm64 = machine in {"arm64", "aarch64"}

        if platform_key.startswith("win"):
            if is_arm64:
                return 2 if "win_arm64" in lowered else 0
            return 2 if "win_amd64" in lowered else 0

        if platform_key.startswith("linux"):
            if "win_" in lowered or "macosx" in lowered:
                return 0
            arch_tags = (
                ("aarch64", "arm64") if is_arm64 else ("x86_64", "amd64")
            )
            if not any(tag in lowered for tag in arch_tags):
                return 0
            if "manylinux" in lowered:
                return 3
            if "linux" in lowered:
                return 1
            return 0

        if platform_key == "darwin":
            if "macosx" not in lowered:
                return 0
            exact_arch = "arm64" if is_arm64 else "x86_64"
            if exact_arch in lowered:
                return 3
            if "universal2" in lowered:
                return 2
            return 0

        msg = f"Unsupported platform for wheel selection: {platform_key}"
        raise RuntimeError(msg)
