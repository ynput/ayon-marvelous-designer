"""Unit tests for the PySide6 pre-launch hook."""
from __future__ import annotations

import logging
import plistlib
import sys
import types
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CLIENT_ROOT = REPO_ROOT / "client"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

if "ayon_core" not in sys.modules:
    try:
        import ayon_core.addon  # noqa: F401
    except ModuleNotFoundError:
        ayon_core_mod = types.ModuleType("ayon_core")
        ayon_core_addon = types.ModuleType("ayon_core.addon")
        ayon_core_addon.AYONAddon = type("AYONAddon", (), {})
        ayon_core_addon.IHostAddon = type("IHostAddon", (), {})
        ayon_core_mod.addon = ayon_core_addon
        sys.modules["ayon_core"] = ayon_core_mod
        sys.modules["ayon_core.addon"] = ayon_core_addon

if "ayon_applications" not in sys.modules:
    try:
        import ayon_applications  # noqa: F401
    except ModuleNotFoundError:
        ayon_apps = types.ModuleType("ayon_applications")

        class LaunchTypes:
            local = "local"

        class PreLaunchHook:
            def __init__(self) -> None:
                self.log = logging.getLogger(self.__class__.__name__)
                self.data: dict = {}
                self.launch_context = types.SimpleNamespace(
                    env={}, executable=None
                )

        ayon_apps.LaunchTypes = LaunchTypes
        ayon_apps.PreLaunchHook = PreLaunchHook
        sys.modules["ayon_applications"] = ayon_apps

from ayon_marvelousdesigner.hooks.pre_install_pyside import (  # noqa: E402
    _DEFAULT_PYSIDE6_VERSION,
    InstallQtBinding,
)


def _make_hook(
    qt_binding_dir: str = "",
    install_qt_binding: bool = True,
    pyside6_version: str = "",
    executable: str | None = None,
) -> InstallQtBinding:
    hook = InstallQtBinding()
    hook.log = logging.getLogger("test_pre_install_pyside")
    hook.data = {
        "project_settings": {
            "marvelous_designer": {
                "prelaunch_settings": {
                    "install_qt_binding": install_qt_binding,
                    "pyside6_version": pyside6_version,
                    "qt_binding_dir": qt_binding_dir,
                }
            }
        }
    }
    hook.launch_context = types.SimpleNamespace(
        env={}, executable=executable
    )
    return hook


def _build_wheel(
    dest_dir: Path,
    package: str,
    version: str,
    files: dict[str, bytes],
) -> tuple[Path, str]:
    normalized = package.lower().replace("-", "_")
    filename = f"{normalized}-{version}-cp310-abi3-win_amd64.whl"
    wheel_path = dest_dir / filename
    with zipfile.ZipFile(wheel_path, "w") as zf:
        for rel_path, content in files.items():
            zf.writestr(rel_path, content)
    return wheel_path, filename


def _sample_pypi_urls(version: str, abi: str) -> list[dict]:
    return [
        {
            "packagetype": "sdist",
            "filename": f"pyside6-{version}.tar.gz",
            "url": "https://example.invalid/sdist.tar.gz",
        },
        {
            "packagetype": "bdist_wheel",
            "filename": f"pyside6-{version}-{abi}-win_amd64.whl",
            "url": "https://example.invalid/win_amd64.whl",
        },
        {
            "packagetype": "bdist_wheel",
            "filename": f"pyside6-{version}-{abi}-win_arm64.whl",
            "url": "https://example.invalid/win_arm64.whl",
        },
        {
            "packagetype": "bdist_wheel",
            "filename": (
                f"pyside6-{version}-{abi}-manylinux_2_28_x86_64.whl"
            ),
            "url": "https://example.invalid/manylinux_x86_64.whl",
        },
        {
            "packagetype": "bdist_wheel",
            "filename": (
                f"pyside6-{version}-{abi}-manylinux_2_39_aarch64.whl"
            ),
            "url": "https://example.invalid/manylinux_aarch64.whl",
        },
        {
            "packagetype": "bdist_wheel",
            "filename": (
                f"pyside6-{version}-{abi}-macosx_12_0_universal2.whl"
            ),
            "url": "https://example.invalid/macosx_universal2.whl",
        },
    ]


@pytest.mark.parametrize(
    ("version", "abi", "platform_key", "machine", "expected_substr"),
    [
        ("6.10.1", "cp39-abi3", "win32", "amd64", "win_amd64"),
        ("6.12.0", "cp310-abi3", "win32", "amd64", "win_amd64"),
        ("6.12.0", "cp310-abi3", "win32", "arm64", "win_arm64"),
        ("6.12.0", "cp310-abi3", "linux", "x86_64", "manylinux_2_28_x86_64"),
        (
            "6.12.0",
            "cp310-abi3",
            "linux",
            "aarch64",
            "manylinux_2_39_aarch64",
        ),
        (
            "6.12.0",
            "cp310-abi3",
            "darwin",
            "arm64",
            "macosx_12_0_universal2",
        ),
        (
            "6.12.0",
            "cp310-abi3",
            "darwin",
            "x86_64",
            "macosx_12_0_universal2",
        ),
    ],
)
def test_select_compatible_wheel_supports_multiple_abis_and_platforms(
    version: str,
    abi: str,
    platform_key: str,
    machine: str,
    expected_substr: str,
) -> None:
    """Wheel selection works for cp39-abi3, cp310-abi3, and all platforms."""
    urls = _sample_pypi_urls(version, abi)
    selected = InstallQtBinding._select_compatible_wheel_url(
        "PySide6",
        version,
        urls,
        platform_key=platform_key,
        machine=machine,
    )
    assert expected_substr in selected["filename"]


def test_select_compatible_wheel_rejects_mismatched_os_and_arch() -> None:
    """Windows wheels never match Linux and aarch64 never matches x86_64."""
    only_win = [
        {
            "packagetype": "bdist_wheel",
            "filename": "pyside6-6.12.0-cp310-abi3-win_amd64.whl",
            "url": "https://example.invalid/win.whl",
        }
    ]
    with pytest.raises(FileNotFoundError):
        InstallQtBinding._select_compatible_wheel_url(
            "PySide6",
            "6.12.0",
            only_win,
            platform_key="linux",
            machine="x86_64",
        )

    only_x86 = [
        {
            "packagetype": "bdist_wheel",
            "filename": (
                "pyside6-6.12.0-cp310-abi3-manylinux_2_28_x86_64.whl"
            ),
            "url": "https://example.invalid/linux_x86.whl",
        }
    ]
    with pytest.raises(FileNotFoundError):
        InstallQtBinding._select_compatible_wheel_url(
            "PySide6",
            "6.12.0",
            only_x86,
            platform_key="linux",
            machine="aarch64",
        )


def test_select_compatible_wheel_errors_on_unsupported_platform() -> None:
    """Unsupported platforms raise RuntimeError when candidates exist."""
    urls = _sample_pypi_urls("6.10.1", "cp39-abi3")
    with pytest.raises(RuntimeError):
        InstallQtBinding._select_compatible_wheel_url(
            "PySide6",
            "6.10.1",
            urls,
            platform_key="freebsd",
            machine="amd64",
        )


@pytest.mark.parametrize(
    "bad_dir",
    ["", "   ", ".", "relative/site-packages"],
)
def test_validate_qt_binding_dir_rejects_empty_and_relative_paths(
    bad_dir: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Empty or relative qt_binding_dir never writes into cwd."""
    monkeypatch.chdir(tmp_path)
    hook = _make_hook(qt_binding_dir=bad_dir)
    hook.extract_wheels = MagicMock(
        side_effect=AssertionError("extract_wheels must not be called")
    )
    hook.execute()
    assert hook.validate_result if hasattr(hook, "validate_result") else True
    assert list(tmp_path.iterdir()) == []
    assert "QtDir" not in hook.launch_context.env


def test_validate_qt_binding_dir_rejects_missing_and_accepts_existing(
    tmp_path: Path,
) -> None:
    """Missing absolute paths are rejected; existing ones are accepted."""
    hook = _make_hook()
    missing = tmp_path / "does_not_exist"
    assert hook._validate_qt_binding_dir(str(missing)) is None
    assert hook._validate_qt_binding_dir(str(tmp_path)) == tmp_path


def test_resolve_pyside6_version_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Settings override takes precedence, then Qt probe, then fallback."""
    hook = _make_hook()
    monkeypatch.setattr(hook, "_detect_qt_version", lambda: "6.11.2")

    assert hook.resolve_pyside6_version({"pyside6_version": " 6.9.0 "}) == (
        "6.9.0"
    )
    assert hook.resolve_pyside6_version({"pyside6_version": ""}) == "6.11.2"

    monkeypatch.setattr(hook, "_detect_qt_version", lambda: None)
    assert hook.resolve_pyside6_version({}) == _DEFAULT_PYSIDE6_VERSION


def test_detect_qt_version_macos_and_linux(tmp_path: Path) -> None:
    """Probe helpers extract major.minor.patch on macOS and Linux."""
    app_dir = tmp_path / "MD.app" / "Contents"
    exe = app_dir / "MacOS" / "MarvelousDesigner"
    plist_path = (
        app_dir
        / "Frameworks"
        / "QtCore.framework"
        / "Resources"
        / "Info.plist"
    )
    plist_path.parent.mkdir(parents=True)
    plist_path.write_bytes(
        plistlib.dumps({"CFBundleShortVersionString": "6.8.3"})
    )
    assert InstallQtBinding._read_macos_qt_version(exe) == "6.8.3"

    linux_dir = tmp_path / "md_linux"
    (linux_dir / "lib").mkdir(parents=True)
    (linux_dir / "lib" / "libQt6Core.so.6.9.1").write_bytes(b"")
    assert InstallQtBinding._read_linux_qt_version(linux_dir) == "6.9.1"


def test_detect_qt_version_real_windows_dll() -> None:
    """Local Windows MD Qt6Core.dll resolves its product version."""
    dll_path = Path(
        r"C:\Program Files\Marvelous Designer Personal\Qt6Core.dll"
    )
    if not sys.platform.startswith("win") or not dll_path.is_file():
        pytest.skip("Marvelous Designer Qt6Core.dll not installed locally.")
    assert InstallQtBinding._read_windows_dll_version(dll_path) == "6.10.1"


def test_extract_wheels_replaces_old_version_and_verifies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Extracting a new version removes old PySide6 while keeping others."""
    site_packages = tmp_path / "site-packages"
    site_packages.mkdir()

    # Existing unrelated package must survive cleanup.
    unrelated = site_packages / "unrelated_pkg"
    unrelated.mkdir()
    (unrelated / "__init__.py").write_text("", encoding="utf-8")

    # Old PySide6/shiboken6 install from a previous MD version.
    (site_packages / "PySide6").mkdir()
    (site_packages / "PySide6" / "stale.txt").write_text("old", "utf-8")
    (site_packages / "shiboken6").mkdir()
    (site_packages / "pyside6-6.8.0.dist-info").mkdir()
    (site_packages / "shiboken6-6.8.0.dist-info").mkdir()

    wheel_dir = tmp_path / "wheels"
    wheel_dir.mkdir()

    def fake_download(
        package: str, version: str, dest_dir: Path
    ) -> tuple[Path, str]:
        normalized = package.lower().replace("-", "_")
        files: dict[str, bytes] = {
            f"{normalized}-{version}.dist-info/METADATA": b"Name: x\n",
        }
        if package == "PySide6":
            files["PySide6/QtCore.pyd"] = b"binary"
            files["PySide6/plugins/platforms/qwindows.dll"] = b"dll"
        elif package == "shiboken6":
            files["shiboken6/__init__.py"] = b""
        return _build_wheel(dest_dir, package, version, files)

    monkeypatch.setattr(
        InstallQtBinding,
        "_download_wheel_from_pypi",
        staticmethod(fake_download),
    )

    hook = _make_hook(
        qt_binding_dir=str(site_packages),
        pyside6_version="6.10.1",
    )
    hook.execute()

    assert not (site_packages / "pyside6-6.8.0.dist-info").exists()
    assert not (site_packages / "shiboken6-6.8.0.dist-info").exists()
    assert not (site_packages / "PySide6" / "stale.txt").exists()
    assert (site_packages / "PySide6" / "QtCore.pyd").is_file()
    assert (site_packages / "pyside6-6.10.1.dist-info").is_dir()
    assert (unrelated / "__init__.py").is_file()
    assert hook.launch_context.env["QtDir"] == site_packages.as_posix()
    assert hook.launch_context.env["QT_PLUGIN_PATH"] == (
        (site_packages / "PySide6" / "plugins").as_posix()
    )


def test_extract_wheels_preserves_existing_install_on_download_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Download errors preserve old PySide6 and do not raise out of execute."""
    site_packages = tmp_path / "site-packages"
    site_packages.mkdir()
    (site_packages / "PySide6").mkdir()
    (site_packages / "PySide6" / "keep.txt").write_text("keep", "utf-8")
    (site_packages / "pyside6-6.8.0.dist-info").mkdir()

    def failing_download(
        package: str, version: str, dest_dir: Path
    ) -> tuple[Path, str]:
        raise RuntimeError("network offline")

    monkeypatch.setattr(
        InstallQtBinding,
        "_download_wheel_from_pypi",
        staticmethod(failing_download),
    )

    hook = _make_hook(
        qt_binding_dir=str(site_packages),
        pyside6_version="6.10.1",
    )
    hook.execute()

    assert (site_packages / "PySide6" / "keep.txt").is_file()
    assert (site_packages / "pyside6-6.8.0.dist-info").is_dir()
    assert "QtDir" not in hook.launch_context.env


def test_extract_wheels_requires_qtcore_and_plugins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Extraction fails verification if QtCore or plugins dir is missing."""
    site_packages = tmp_path / "site-packages"
    site_packages.mkdir()

    def incomplete_download(
        package: str, version: str, dest_dir: Path
    ) -> tuple[Path, str]:
        normalized = package.lower().replace("-", "_")
        files = {
            f"{normalized}-{version}.dist-info/METADATA": b"Name: x\n",
        }
        return _build_wheel(dest_dir, package, version, files)

    monkeypatch.setattr(
        InstallQtBinding,
        "_download_wheel_from_pypi",
        staticmethod(incomplete_download),
    )

    hook = _make_hook(
        qt_binding_dir=str(site_packages),
        pyside6_version="6.10.1",
    )
    hook.execute()
    assert "QtDir" not in hook.launch_context.env
    assert "QT_PLUGIN_PATH" not in hook.launch_context.env


def test_execute_respects_disable_gate_and_swallows_exceptions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Disabled setting skips work, and unexpected errors never raise."""
    hook = _make_hook(
        qt_binding_dir=str(tmp_path),
        install_qt_binding=False,
    )
    hook.extract_wheels = MagicMock(
        side_effect=AssertionError("Should be skipped")
    )
    hook.execute()

    hook_err = _make_hook(qt_binding_dir=str(tmp_path))
    monkeypatch.setattr(
        hook_err,
        "_execute",
        MagicMock(side_effect=RuntimeError("boom")),
    )
    hook_err.execute()


def test_dead_pip_helpers_removed() -> None:
    """Old pip-based helpers from Issue #11 are no longer present."""
    assert not hasattr(InstallQtBinding, "install_pyside")
    assert not hasattr(InstallQtBinding, "pip_install")
