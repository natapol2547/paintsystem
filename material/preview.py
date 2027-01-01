"""Shows one channel on the model without lights, to see what is painted on it."""
import bpy

from ..stack.active import active_channel
from ..stack.read import is_data
from . import find

PREVIEW = "paint_system_preview"  # marks the nodes that are only there for the preview
VIEW_TRANSFORM = "paint_system_view_transform"  # on the scene: what it used before the preview


def is_on(material):
    return material.node_tree is not None and any(PREVIEW in node for node in material.node_tree.nodes)


def show(material, channel):
    """Show only this channel. The shader stays linked, to a Mix Shader that hides it."""
    hide(material)
    output = find.active_output(material.node_tree)
    if output is None:
        return
    links = material.node_tree.links
    gamma = _new_node(material, "ShaderNodeGamma", output, 3)
    emission = _new_node(material, "ShaderNodeEmission", output, 2)
    mix = _new_node(material, "ShaderNodeMixShader", output, 1)
    # Images of numbers are shown as the brush painted them, not as light.
    gamma.inputs["Gamma"].default_value = 2.2 if is_data(channel) else 1.0
    mix.inputs["Fac"].default_value = 1.0
    surface = output.inputs["Surface"]
    if surface.is_linked:
        links.new(surface.links[0].from_socket, mix.inputs[1])
    shown = find.group_node(material).outputs[channel.name]
    if shown.type == 'VALUE':
        # Blender 5 would show the colors of the paint, but the shader only gets one number.
        number = _new_node(material, "ShaderNodeMath", output, 4)
        links.new(shown, number.inputs[0])
        number.inputs[1].default_value = 0.0
        shown = number.outputs[0]
    links.new(shown, gamma.inputs["Color"])
    links.new(gamma.outputs["Color"], emission.inputs["Color"])
    links.new(emission.outputs["Emission"], mix.inputs[2])
    links.new(mix.outputs["Shader"], surface)


def hide(material):
    """Show the shader again."""
    node_tree = material.node_tree
    for node in [node for node in node_tree.nodes if PREVIEW in node]:
        if node.bl_idname == "ShaderNodeMixShader" and node.inputs[1].is_linked:
            for link in list(node.outputs["Shader"].links):
                node_tree.links.new(node.inputs[1].links[0].from_socket, link.to_socket)
        node_tree.nodes.remove(node)


def follow(tree):
    """Show the channel that is active now in the materials that show only one."""
    for material in find.materials_using(tree):
        if is_on(material):
            show(material, active_channel(tree))


def update_view(scene):
    """A preview has the colors of the brush only without a view transform such as AgX."""
    settings = scene.view_settings
    if any(map(is_on, bpy.data.materials)):
        if VIEW_TRANSFORM not in scene:
            scene[VIEW_TRANSFORM] = settings.view_transform
            set_view_transform(settings, 'Standard')
    elif VIEW_TRANSFORM in scene:
        if settings.view_transform == 'Standard':
            set_view_transform(settings, scene[VIEW_TRANSFORM])
        del scene[VIEW_TRANSFORM]


def set_view_transform(settings, name):
    try:
        settings.view_transform = name
    except TypeError:
        pass  # another color configuration may not have it


def _new_node(material, idname, output, place):
    node = material.node_tree.nodes.new(idname)
    node[PREVIEW] = True
    node.location = output.location.x - 200.0 * place, output.location.y + 250.0
    return node
