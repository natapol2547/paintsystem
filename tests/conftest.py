"""Loads the repository as the `paint_system` add-on inside the bpy module."""
import importlib.util
import os
import sys
from pathlib import Path

import bpy
import gpu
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


def pytest_sessionfinish(session, exitstatus):
    session.config.exit_status = int(exitstatus)


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    """Leave without Blender's own cleanup, which can crash or hang when bpy runs outside the Blender app."""
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(config.exit_status)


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


@pytest.fixture
def cube():
    """An active cube with a Principled material."""
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.object
    material = bpy.data.materials.new("Paint Me")
    if not material.use_nodes:
        material.use_nodes = True
    obj.active_material = material
    return obj


@pytest.fixture
def plane():
    """An active plane whose UV map fills the image, with Paint System in its material."""
    from paint_system.material import setup

    bpy.ops.mesh.primitive_plane_add()
    obj = bpy.context.object
    setup.ensure_tree(obj)
    return obj


@pytest.fixture(scope="session")
def graphics():
    """Skips a test where nothing can be drawn. Without a window, Blender can only do that from 5.2 on."""
    if sys.platform == "linux" and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        pytest.skip("Blender would crash without a display")
    try:
        if hasattr(gpu, "init"):
            gpu.init()
        gpu.platform.renderer_get()
    except SystemError as error:
        pytest.skip(str(error))
