"""Loads the repository as the `paint_system` add-on inside the bpy module."""
import importlib.util
import sys
from pathlib import Path

import bpy
import pytest

ROOT = Path(__file__).parent.parent


def _load_add_on():
    spec = importlib.util.spec_from_file_location(
        "paint_system", ROOT / "__init__.py", submodule_search_locations=[str(ROOT)])
    module = importlib.util.module_from_spec(spec)
    sys.modules["paint_system"] = module
    spec.loader.exec_module(module)
    return module


add_on = _load_add_on()


@pytest.fixture(scope="session", autouse=True)
def registered():
    add_on.register()
    yield
    add_on.unregister()


@pytest.fixture(autouse=True)
def empty_file(registered):
    bpy.ops.wm.read_factory_settings(use_empty=True)


@pytest.fixture
def tree():
    return bpy.data.node_groups.new("Painting", "PaintSystemTree")
