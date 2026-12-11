"""Collect current work file."""
import os
from pathlib import Path
from typing import ClassVar

import pyblish.api


class CollectWorkfile(pyblish.api.InstancePlugin):
    """Inject the current working file into context."""

    order = pyblish.api.CollectorOrder - 0.01
    label = "Collect Workfile"
    hosts: ClassVar[list[str]] = ["marvelousdesigner"]
    families: ClassVar[list[str]] = ["workfile"]

    def process(self, instance: pyblish.api.Instance) -> None:
        """Inject the current working file.

        Args:
            instance (pyblish.api.Instance): The instance to process.
        """
        context = instance.context
        current_file = context.data.get("currentFile")
        ayon_temp_dir = os.getenv("AYON_TEMP_DIR", "")
        if not current_file or (
            ayon_temp_dir
            and Path(current_file).parent.resolve()
            == Path(ayon_temp_dir).resolve()
        ):
            self.log.warning(
                "Deactivating workfile instance because no current "
                "filepath is found. Please save your workfile."
            )
            instance.data["publish"] = False
            return

        filepath = Path(current_file)
        ext = filepath.suffix.lstrip(".")
        instance.data.update(
            {
                "setMembers": [filepath.as_posix()],
                "frameStart": context.data.get("frameStart", 1),
                "frameEnd": context.data.get("frameEnd", 1),
                "handleStart": context.data.get("handleStart", 1),
                "handleEnd": context.data.get("handleEnd", 1),
                "representations": [
                    {
                        "name": ext,
                        "ext": ext,
                        "files": filepath.name,
                        "stagingDir": filepath.parent.as_posix(),
                    }
                ],
            }
        )
