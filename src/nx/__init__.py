"""NX — native Linux companion app for Nothing and CMF audio devices."""

from pathlib import Path

__version__ = "0.1.0"


def get_assets_dir() -> Path:
    """Resolve the ``assets/devices`` directory dynamically.

    Checks ``<repo>/assets/devices`` (in-repo checkout), ``<package>/assets/devices``
    (bundled install), and ``/usr/share/nx/assets/devices`` (system package install).
    """
    pkg_dir = Path(__file__).resolve().parent
    candidates = [
        pkg_dir.parents[1] / "assets" / "devices",
        pkg_dir / "assets" / "devices",
        Path("/usr/share/nx/assets/devices"),
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0]


def get_device_asset_path(filename: str) -> Path:
    """Return the path to a device PNG asset inside ``assets/devices``."""
    return get_assets_dir() / filename


def get_app_icon_path() -> Path | None:
    """Locate the NX application icon in-repo or in system hicolor paths."""
    pkg_dir = Path(__file__).resolve().parent
    candidates = [
        pkg_dir.parents[1] / "NX icon.png",
        Path("/usr/share/icons/hicolor/512x512/apps/nx.png"),
        Path("/usr/share/icons/hicolor/256x256/apps/nx.png"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None
