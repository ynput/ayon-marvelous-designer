"""Creator plugin for Marvelous Designer Zfab products.

This module provides the CreateZFab creator class for generating
zfab product instances in Marvelous Designer.
"""

# Marvelous Designer Module API
import fabric_api
from ayon_core.lib import BoolDef
from ayon_marvelousdesigner.api import plugin
from ayon_marvelousdesigner.api.pipeline import set_instance


class CreateZFab(plugin.MDCreator):
    """ZFab creator for Marvelous Designer."""
    identifier = "io.ayon.creators.marvelousdesigner.zfab"
    label = "Zfab"
    product_base_type = "zfab"
    product_type = product_base_type
    icon = "picture-o"

    def create(self, product_name: str,
               instance_data: dict, pre_create_data: dict) -> None:
        """Create a new zfab product instance in Marvelous Designer.

        Args:
            product_name (str): The name of the product to create.
            instance_data (dict): Data associated with the instance.
            pre_create_data (dict): Pre-creation configuration data.
        """
        if pre_create_data.get("use_selection"):
            fabric_index = fabric_api.GetCurrentFabricIndex()
            instance_data["fabricIndex"] = fabric_index
        else:
            fabric_index = 1
            instance_data["fabricIndex"] = fabric_index

        instance_data["fabricName"] = fabric_api.GetFabricName(fabric_index)
        instance = self.create_instance_in_context(product_name,
                                                   instance_data)

        set_instance(
            instance_id=instance["instance_id"],
            instance_data=instance.data_to_store()
        )

    @staticmethod
    def get_pre_create_attr_defs() -> list:
        """Get pre-creation attribute definitions.

        Returns:
            list: List of attribute definitions for pre-creation configuration.
        """
        return [
            BoolDef("use_selection", label="Use selection")
        ]
