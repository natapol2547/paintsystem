import bpy
import pytest
from layout import draw, draw_node

from paint_system.material import find, setup
from paint_system.nodes import changes
from paint_system.stack import images
from paint_system.stack.active import active_channel, active_layer, select
from paint_system.stack.read import group_output, mask_of, rows
from paint_system.ui import icons

ops = bpy.ops.paint_system
EVERY_PANEL = (
    "paint_system_brush", "paint_system_brush_advanced", "paint_system_palette",
    "paint_system_color_history", "paint_system_image", "paint_system_mapping", "paint_system_mask")


def tree():
    return find.paint_system_tree(bpy.context.object.active_material)


def main(**options):
    return draw(bpy.types.PAINT_SYSTEM_PT_main, **options)


def layers(**options):
    return draw(bpy.types.PAINT_SYSTEM_PT_layers, **options)


def channels(**options):
    return draw(bpy.types.PAINT_SYSTEM_PT_channels, **options)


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
    if width == 300:
        assert listed == [
            "expanded | Folder 1 | 1.0 | mute", "color | Solid Color 1 | Paint On | 0.5 | mute", "Image 1 | 1.0 | mute",
            "paint_system_base_color | Base | mute"]
    else:
        assert listed == [
            "expanded | Folder 1 | mute", "color | Solid Color 1 | Paint On | mute", "Image 1 | mute",
            "paint_system_base_color | Base | mute"]
    tree().nodes["Folder"].expanded = False
    assert not any("Solid Color 1 |" in line for line in layers())


def test_every_kind_of_layer(cube):
    ops.new_image_layer(size='CUSTOM', width=8, height=8)
    ops.copy_layer()
    ops.paste_linked_layers()
    ops.new_adjustment_layer(adjustment='GAMMA')
    ops.new_adjustment_layer(adjustment='CURVES')
    ops.new_gradient_layer(gradient='LINEAR')
    ops.new_texture_layer(texture='NOISE')
    ops.new_node_group_layer(node_group=bpy.data.node_groups.new("Mine", "ShaderNodeTree").name)
    ops.new_folder()
    ops.new_solid_color_layer()
    ops.add_mask(size='CUSTOM', width=8, height=8)
    for row in rows(tree().channels["Color"]):
        select(tree(), row.layer)
        for width in (180, 300):
            assert "Layer Settings" in layers(width=width, open_panels=EVERY_PANEL)
        draw(bpy.types.PAINT_SYSTEM_MT_layer)
        draw(bpy.types.PAINT_SYSTEM_MT_filters)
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


def test_base_color_of_other_channels(cube):
    setup.ensure_tree(cube)
    ops.add_channel(name="Roughness")
    ops.new_solid_color_layer()
    assert "Base (0.5) | mute" in layers()
    ops.add_channel(name="Emission")
    ops.new_solid_color_layer()
    assert "default_value | Base | mute" in layers()


def test_channel_settings(cube):
    assert not bpy.types.PAINT_SYSTEM_PT_channels.poll(bpy.context)
    setup.ensure_tree(cube)
    assert channels() == [
        "Color", "Preview Channel", "name", "Remove Channel", "Move Channel", "Move Channel", "Channel Settings",
        "Alpha Output"]
    ops.add_channel(name="Roughness")
    assert channels()[-1] == "Alpha Output"
    for name, settings in (
            ("Height", ["default_value", "default_value"]), ("Normal", ["space", "uv_map", "default_value"]),
            ("Emission", ["default_value"])):
        ops.add_channel(name=name)
        assert channels()[channels().index("Alpha Output") + 1:] == settings
    ops.add_custom_channel(type='VECTOR')
    assert channels()[-1] == "Not linked to the shader"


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
    assert channels().count("name") == 2
    assert "Roughness" in channels() and "Roughness" not in channels(width=200)  # no name in the header
    assert draw(bpy.types.PAINT_SYSTEM_PT_channel).count("name") == 2
    for name in ("add_layer", "add_gradient", "add_texture", "add_adjustment", "add_geometry", "layer", "add_channel"):
        assert draw(getattr(bpy.types, f"PAINT_SYSTEM_MT_{name}"))


def test_material_popover(cube):
    assert "Remove Paint System" not in draw(bpy.types.PAINT_SYSTEM_PT_material)
    setup.ensure_tree(cube)
    assert "Remove Paint System" in draw(bpy.types.PAINT_SYSTEM_PT_material)
    cube.data.materials.append(None)
    assert "Empty Slot" in draw(bpy.types.PAINT_SYSTEM_PT_material)
    cube.active_material_index = 1
    assert "Empty Slot" in main()


def test_light_theme_icons_have_a_normal_version():
    names = {path.stem for path in icons.FOLDER.glob("*.png")}
    dark = {path.stem for path in (icons.FOLDER / "light_theme").glob("*.png")}
    assert dark and dark <= names


def test_warning_near_the_image_limit_of_eevee(cube):
    ops.new_image_layer(size='CUSTOM', width=4, height=4)
    for _copy in range(26):
        ops.duplicate_layer()
    warning = "Near EEVEE's image limit"
    ops.copy_layer()
    ops.paste_linked_layers()
    assert warning not in layers()
    ops.duplicate_layer()
    assert warning in layers()
    ops.new_filter_layer()
    active_layer(tree()).result.fingerprint = "made"
    changes.notify(tree())
    assert warning not in layers()  # the filter shows one image instead of those below


def test_only_what_is_no_image_yet_converts_to_one(cube):
    ops.new_image_layer(size='CUSTOM', width=8, height=8)
    assert "Convert to Image Layer" not in draw(bpy.types.PAINT_SYSTEM_MT_layer)
    ops.new_solid_color_layer()
    assert "Convert to Image Layer" in draw(bpy.types.PAINT_SYSTEM_MT_layer)


def test_brush_and_color(cube):
    ops.new_image_layer(size='CUSTOM', width=8, height=8)
    assert "Brush" not in main()
    ops.toggle_paint_mode()
    shown = main(open_panels=EVERY_PANEL)
    assert "Brush" in shown
    if bpy.context.tool_settings.image_paint.brush is not None:  # only in Blender 4.2, without the full app
        assert "Color Palette" in shown and "Color History" in shown
        assert {"color", "size", "strength"} <= set(draw(bpy.types.PAINT_SYSTEM_PT_paint_menu))


def test_color_window_settings():
    assert {"paint_system_color_model", "color_picker_type"} <= set(draw(bpy.types.PAINT_SYSTEM_PT_color_window))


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


def test_tree_without_a_group_output(cube):
    """Deleting the Group Output in the node editor is allowed. The next layer brings it back."""
    ops.new_solid_color_layer()
    tree().nodes.remove(group_output(tree()))
    changes.flush()
    assert "Color" in channels()
    main()
    assert not any("Solid Color" in line for line in layers())
    ops.new_solid_color_layer()
    assert any("Solid Color" in line for line in layers())


MAPPING = ["mapping_location", "mapping_rotation", "mapping_scale"]


def test_nodes_show_what_the_sidebar_shows(cube):
    ops.new_image_layer(name="Paint")
    ops.add_mask()
    painting = tree()
    image = active_layer(painting)
    blending = ["blend_mode", "clip", "lock_alpha", "lock", "opacity"]
    shown = [*blending, "image", "interpolation", "extension", "show_mapping", "coordinates"]
    assert draw_node(image) == shown
    image.show_mapping = True
    assert draw_node(image) == [*shown, "uv_map", *MAPPING]
    image.coordinates = 'Decal'
    assert "interpolation" in draw_node(image) and "extension" not in draw_node(image)
    image.coordinates = 'UV'
    assert draw_node(mask_of(image)) == ["image", "uv_map", "invert"]
    blending.remove("lock_alpha")

    ops.new_solid_color_layer()
    assert draw_node(active_layer(painting)) == [*blending, "color"]
    ops.new_adjustment_layer(adjustment='GAMMA')
    assert draw_node(active_layer(painting)) == [*blending, "adjustment", "gamma"]
    ops.new_gradient_layer()
    active_layer(painting).show_mapping = True
    shown = draw_node(active_layer(painting))
    assert shown[:4] == blending and {"node_group", "coordinates", "object"} <= set(shown)
    ops.new_random_color_layer()
    assert draw_node(active_layer(painting)) == [*blending, "color", "hue", "saturation", "value", "seed"]
    ops.new_attribute_layer()
    layer = active_layer(painting)
    assert draw_node(layer) == [*blending, "source", "attribute"]
    layer.source = 'OBJECT'
    assert draw_node(layer) == [*blending, "source", "attribute"]
    ops.new_folder()
    assert draw_node(active_layer(painting)) == blending
    bpy.context.view_layer.objects.active = None
    assert "uv_map" in draw_node(image)


def test_mapping_panel(cube):
    ops.new_image_layer(name="Paint")
    shown = layers()
    assert shown.index("Image") < shown.index("Mapping") < shown.index("Mask")
    assert "coordinates" in shown and "mapping_scale" not in shown  # closed, because it follows a UV map
    shown = layers(open_panels=("paint_system_mapping",))
    assert shown[shown.index("coordinates"):][:len(MAPPING) + 2] == ["coordinates", "uv_map", *MAPPING]
    assert "Reset Mapping" not in shown
    active_layer(tree()).mapping_scale = (2.0, 2.0, 2.0)
    assert "Reset Mapping to paint" in layers()
    shown = layers(open_panels=("paint_system_mapping",))
    assert "Reset Mapping" in shown and "Reset Mapping to paint" in shown
    ops.new_gradient_layer()
    assert "mapping_scale" in layers()
    for add in (ops.new_solid_color_layer, ops.new_folder):
        add()
        assert "Mapping" not in layers()
    ops.new_gradient_layer(gradient='DISTANCE')
    assert "Mapping" not in layers()


def test_settings_of_a_placed_image(cube):
    ops.new_image_layer(name="Paint")
    layer = active_layer(tree())
    layer.show_mapping = True
    for coordinates, settings in (
            ('Projection', ["Set from View", "View from Projection"]), ('Decal', ["object", "Add Guide"]),
            ('Window', [])):
        layer.coordinates = coordinates
        shown = layers()
        start = shown.index("coordinates") + 1
        assert shown[start:start + len(settings)] == settings
        assert draw_node(layer)[-len(settings) - 4:] == ["coordinates", *settings, *MAPPING]
    layer.object = cube
    layer.coordinates = 'Decal'
    assert "Select Guide" in layers()


def test_nodes_show_which_layers_are_linked(cube):
    ops.new_image_layer(name="Paint")
    painting = tree()
    source = active_layer(painting)
    ops.copy_layer()
    ops.paste_linked_layers()
    linked = active_layer(painting)
    assert draw_node(linked)[0] == "Linked to Paint"
    assert draw_node(source)[0] == "Shown by 2 linked layers"
    ops.remove_layer()
    assert draw_node(source)[0] == "Shown by 1 linked layer"
    linked = active_layer(painting)
    painting.nodes.remove(source)
    assert draw_node(painting.nodes[linked.name])[0] == "Linked to a layer that is gone"
