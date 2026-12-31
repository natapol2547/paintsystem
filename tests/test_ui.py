import bpy
import pytest
from layout import draw

from paint_system.material import find, setup
from paint_system.nodes import changes
from paint_system.stack import images
from paint_system.stack.active import active_channel, active_layer, select
from paint_system.stack.read import rows

ops = bpy.ops.paint_system
EVERY_PANEL = (
    "paint_system_channels", "paint_system_brush", "paint_system_brush_advanced", "paint_system_palette",
    "paint_system_image", "paint_system_mask")


def tree():
    return find.paint_system_tree(bpy.context.object.active_material)


def main(**options):
    return draw(bpy.types.PAINT_SYSTEM_PT_main, **options)


def layers(**options):
    return draw(bpy.types.PAINT_SYSTEM_PT_layers, **options)


def use_as_base(material, idname):
    node = material.node_tree.nodes.new(idname)
    material.node_tree.links.new(node.outputs[0], find.surface(material).inputs["Base Color"])
    return node


def test_no_object():
    assert "Select a mesh to paint" in main()
    assert not bpy.types.PAINT_SYSTEM_PT_layers.poll(bpy.context)


def test_before_the_first_layer(cube):
    shown = layers()
    assert "Base" in shown and "New Layer" in shown
    assert "Toggle Paint Mode" not in main()
    texture = use_as_base(cube.active_material, "ShaderNodeTexImage")
    texture.image = images.new("bricks.png", 4, 4)
    assert "Base (bricks.png)" in layers()
    assert len(bpy.data.node_groups) == 0


def test_object_without_a_material(cube):
    cube.data.materials.clear()
    assert "New Layer" in layers()
    main()


def test_material_without_a_surface(cube):
    cube.active_material.node_tree.nodes.clear()
    assert "Add Principled BSDF" in layers()


@pytest.mark.parametrize("width", [180, 300])
def test_layers_are_listed_in_order(cube, width):
    ops.new_image_layer(size='CUSTOM', width=8, height=8)
    ops.new_folder()
    ops.new_solid_color_layer()
    ops.add_mask(size='CUSTOM', width=8, height=8)
    active_layer(tree()).opacity = 0.5
    active_layer(tree()).clip = True
    shown = layers(width=width, open_panels=EVERY_PANEL)
    listed = [line for line in shown if line.endswith("| mute")]
    assert listed == ["expanded | Folder 1 | mute", "color | Solid Color 1 | Paint On | mute", "Image 1 | mute",
                      "default_value | Base | mute"]
    tree().nodes["Folder"].expanded = False
    assert not any("Solid Color 1 |" in line for line in layers())


def test_every_kind_of_layer(cube):
    ops.new_image_layer(size='CUSTOM', width=8, height=8)
    ops.new_adjustment_layer(adjustment='GAMMA')
    ops.new_folder()
    ops.new_solid_color_layer()
    ops.add_mask(size='CUSTOM', width=8, height=8)
    for row in rows(tree().nodes["Channel Output"]):
        select(tree(), row.layer)
        for width in (180, 300):
            assert "Layer Settings" in layers(width=width, open_panels=EVERY_PANEL)
        draw(bpy.types.PAINT_SYSTEM_MT_layer)
    select(tree(), None)
    layers()


@pytest.mark.parametrize("idname, expected", [
    ("ShaderNodeTexImage", "image"),
    ("ShaderNodeRGB", "default_value"),
    ("ShaderNodeCombineColor", "default_value"),
    ("ShaderNodeTexNoise", "From Noise Texture"),
])
def test_base_settings(cube, idname, expected):
    use_as_base(cube.active_material, idname)
    setup.ensure_tree(cube)
    assert expected in layers()


def test_warning_before_painting_on_the_original_image(cube):
    use_as_base(cube.active_material, "ShaderNodeTexImage").image = images.new("bricks.png", 4, 4)
    setup.ensure_tree(cube)
    assert "Strokes change the original image" not in layers()
    ops.toggle_paint_mode()
    assert "Strokes change the original image" in layers()


def test_shared_layers_show_how_many_materials_use_them(cube):
    setup.ensure_tree(cube)
    assert "2" not in main()
    cube.active_material = cube.active_material.copy()
    assert "2" in main()
    ops.make_single_user()
    assert "2" not in main()


def test_node_editor_follows_the_object(cube):
    setup.ensure_tree(cube)
    get_tree = type(tree()).get_from_context
    assert get_tree(bpy.context)[0] == tree()
    bpy.context.view_layer.objects.active = None
    assert get_tree(bpy.context)[0] is None


def test_channels_and_menus(cube):
    ops.new_image_layer(size='CUSTOM', width=8, height=8)
    ops.add_channel(name="Roughness")
    assert "Roughness" in main()
    assert "Color" in main(open_panels=EVERY_PANEL)
    for name in ("add_layer", "add_adjustment", "layer", "material", "channel", "add_channel"):
        assert draw(getattr(bpy.types, f"PAINT_SYSTEM_MT_{name}"))


def test_brush_and_color(cube):
    ops.new_image_layer(size='CUSTOM', width=8, height=8)
    assert "Brush" not in main()
    ops.toggle_paint_mode()
    shown = main(open_panels=EVERY_PANEL)
    assert "Brush" in shown
    if bpy.context.tool_settings.image_paint.brush is not None:
        assert "Color Palette" in shown


def test_drawing_changes_nothing(cube):
    ops.new_image_layer(size='CUSTOM', width=8, height=8)
    before = [(node.name, node.select) for node in tree().nodes], len(bpy.data.images)
    layers()
    main()
    assert ([(node.name, node.select) for node in tree().nodes], len(bpy.data.images)) == before


def test_bake_controls(cube):
    ops.new_solid_color_layer()
    menu = draw(bpy.types.PAINT_SYSTEM_MT_bake)
    assert "Bake Color" in menu and "Export Color" in menu
    assert "use_bake" not in layers()
    ops.bake_channel(size='CUSTOM', width=8, height=8)
    shown = layers()
    assert "use_bake" in shown and "Paint Me Color" in shown and "8 x 8 pixels" in shown
    assert not any("Solid Color 1" in line for line in shown)
    active_channel(tree()).use_bake = False
    shown = layers()
    assert "use_bake" in shown and any("Solid Color 1" in line for line in shown)


def test_tree_without_a_channel(cube):
    """Deleting the Channel Output in the node editor is allowed."""
    ops.new_solid_color_layer()
    tree().nodes.remove(active_channel(tree()))
    changes.flush()
    assert "Add Channel" in main() and "Add Channel" in main(open_panels=EVERY_PANEL)
    assert "Add a channel to paint on" in layers()
    ops.add_channel(name="Color")
    ops.new_solid_color_layer()
    assert any("Solid Color" in line for line in layers())
