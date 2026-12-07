"""Server package."""
import re
from typing import Any, Type

from ayon_server.addons import BaseServerAddon

from .settings import DEFAULT_MD_VALUES, MarvelousDesignerSettings


class MarvelousDesignerAddon(BaseServerAddon):
    """Add-on class for the server."""
    settings_model: Type[MarvelousDesignerSettings] = MarvelousDesignerSettings

    async def get_default_settings(self) -> MarvelousDesignerSettings:
        """Return default settings.

        Returns:
            MarvelousDesignerSettings: Default settings instance.
        """
        settings_model_cls = self.get_settings_model()
        return settings_model_cls(**DEFAULT_MD_VALUES)

    async def convert_settings_overrides(
        self,
        source_version: str,
        overrides: dict[str, Any],
    ) -> dict[str, Any]:
        """Convert legacy string qt_binding_dir overrides to multiplatform."""
        prelaunch = overrides.get("prelaunch_settings")
        if isinstance(prelaunch, dict):
            qt_dir = prelaunch.get("qt_binding_dir")
            if isinstance(qt_dir, str):
                is_win_path = bool(
                    re.match(r"^[A-Za-z]:[\\/]", qt_dir)
                    or qt_dir.startswith("/Users/Public/")
                )
                if is_win_path:
                    prelaunch["qt_binding_dir"] = {
                        "windows": qt_dir,
                        "darwin": "",
                        "linux": "",
                    }
                else:
                    prelaunch["qt_binding_dir"] = {
                        "windows": "",
                        "darwin": qt_dir,
                        "linux": qt_dir,
                    }
        return await super().convert_settings_overrides(
            source_version, overrides
        )
