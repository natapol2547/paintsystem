"""Turns a Paint System tree into a plan for its shader node group."""
from typing import NamedTuple

from ..nodes.channel import alpha_socket
from ..nodes.folder import CONTENTS, PASS_THROUGH
from ..nodes.plan import GROUP_INPUT, GROUP_OUTPUT, LayerColor, Output, Plan, add_image, add_uv_map
from ..stack.read import (
    blend_mode_as_one, is_adjustment, is_base, is_filter, is_folder, layers, mask_of, source_of, top_slot)
from .blend import CLEAR, add_blend, add_clipped, add_fade, add_mix

COLUMN = 300.0
ROW = -600.0
SOCKETS = {'COLOR': "NodeSocketColor", 'VALUE': "NodeSocketFloat", 'VECTOR': "NodeSocketVector"}
EMPTY = {'COLOR': CLEAR, 'VALUE': 0.0, 'VECTOR': (0.0, 0.0, 0.0)}


def socket_key(channel, part, in_out):
    """The key of a channel's "color" or "alpha" socket on the shader group."""
    return f"{channel.identifier}/{part}/{in_out.lower()}"


def build_plan(tree):
    plan = Plan()
    plan.add_node(GROUP_INPUT, "NodeGroupInput", location=(-300.0, 0.0))
    results = {}
    shown = {}
    width = 0.0
    for index, channel in enumerate(tree.channels):
        _add_channel_sockets(plan, channel)
        stack = _Stack(plan, channel, shown, y=index * ROW)
        if not channel.hides_layers():
            color, alpha = stack.add_all()
        if channel.is_baked():
            color, alpha = stack.add_bake()
        results[socket_key(channel, "color", 'OUTPUT')] = color
        if channel.use_alpha:
            results[socket_key(channel, "alpha", 'OUTPUT')] = alpha
        width = max(width, stack.x)
    plan.add_node(GROUP_OUTPUT, "NodeGroupOutput", inputs=results, location=(width, 0.0))
    # The layers under a filter or a live bake stay in the plan, linked to nothing that shows. Blender reports changes
    # only of images and node groups that a material uses, and leaves out such nodes when it makes the shader.
    return plan


def plan_layers(channel):
    """A plan of only the layers of one channel, also while it shows its baked image."""
    plan = Plan()
    _Stack(plan, channel, {}, y=0.0).add(top_slot(channel), below=None)
    return plan


class Filtered(NamedTuple):
    """What the filter layers of a channel are made from."""
    plan: Plan
    color: LayerColor  # of all layers
    below: dict  # the color under each filter by the name of its layer, or None if there is nothing
    base: LayerColor
    contents: set  # the outputs that show a single layer or mask


def plan_filters(channel, add_base=None):
    """A plan of the layers of one channel, with what each filter in it changes.

    `add_base(plan)` returns what the Base layer shows. Without it, that is an input of the group.
    """
    plan = Plan()
    plan.add_node(GROUP_INPUT, "NodeGroupInput")
    _add_channel_sockets(plan, channel)
    stack = _Stack(plan, channel, {}, y=0.0)
    if add_base is not None:
        stack.base = add_base(plan)
    color = stack.add_all()
    shown = [part for color in stack.shown.values() if color is not None for part in color]
    base = stack.base or stack.base_inputs()
    shown += [*stack.masks, *base]
    return Filtered(plan, color, stack.filtered, base, {part for part in shown if isinstance(part, Output)})


def _add_channel_sockets(plan, channel):
    name = channel.name
    start = (1.0, 1.0, 1.0, 1.0) if channel.type == 'COLOR' else EMPTY[channel.type]
    is_factor = channel.type == 'VALUE' and channel.paints != ""
    for in_out in ('OUTPUT', 'INPUT'):
        is_input = in_out == 'INPUT'
        plan.add_socket(
            socket_key(channel, "color", in_out), name, in_out, SOCKETS[channel.type],
            default=start if is_input else None, limits=(0.0, 1.0) if is_input and is_factor else None)
        if channel.use_alpha:
            plan.add_socket(
                socket_key(channel, "alpha", in_out), alpha_socket(name), in_out, "NodeSocketFloat",
                default=1.0 if is_input else None, limits=(0.0, 1.0) if is_input else None)


class _Stack:
    """Adds the layers of one channel to a plan, from left to right."""

    def __init__(self, plan, channel, shown, y):
        self.plan = plan
        self.channel = channel
        self.shown = shown  # what each layer shows by name, for the layers linked to it
        self.x = 0.0
        self.y = y
        self.used = set()
        self.filtered = {}  # what is below each filter, by the name of its layer
        self.masks = []
        self.base = None  # what the Base layer shows, or None for the inputs of the group

    def add_all(self):
        """Blend all layers of the channel."""
        return self.add(top_slot(self.channel), below=None) or LayerColor(EMPTY[self.channel.type], 0.0)

    def add_bake(self):
        """Show the baked image of the channel."""
        key = f"{self.channel.identifier}/bake"
        place = self._place()
        vector = add_uv_map(self.plan, key, self.channel.bake.uv_map, place)
        texture = add_image(self.plan, key, self.channel.bake.image, vector, place)
        return LayerColor(Output(texture, "Color"), Output(texture, "Alpha"))

    def base_inputs(self):
        color, alpha = (Output(GROUP_INPUT, socket_key(self.channel, part, 'INPUT')) for part in ("color", "alpha"))
        return LayerColor(color, alpha if self.channel.use_alpha else 1.0)

    def add(self, slot, below):
        """Blend the layers on an input onto `below`. Returns the result, or None if nothing shows."""
        for layer, clipped in self._clip_groups(slot):
            if not layer.mute:
                below = self._add_layer(layer, clipped, below)
        return below

    def _clip_groups(self, slot):
        """Each layer from the bottom up, with the layers above that are clipped to it."""
        groups = []
        for layer in reversed(layers(slot)):
            if layer.name in self.used:
                continue
            self.used.add(layer.name)
            if groups and getattr(layer, "clip", False):
                groups[-1][1].append(layer)
            else:
                groups.append((layer, []))
        return groups

    def _add_layer(self, layer, clipped, below):
        key = self._key(layer)
        if is_folder(layer) and layer.blend_mode == PASS_THROUGH and not clipped and not _holds_filter(layer):
            inside = self.add(layer.inputs[CONTENTS], below)
            if inside is below:
                return below
            return add_fade(
                self.plan, key, layer.label, inside, below, layer.opacity, self._mask(layer), self._place())
        content = self._content(layer, below)
        if content is None:
            return below
        for above in clipped:
            if above.mute:
                continue
            clipped_content = self._content(above, content)
            if clipped_content is not None and is_filter(above):
                clipped_content = LayerColor(clipped_content.color, self._mask(above) or 1.0)
            if clipped_content is not None:
                content = add_clipped(
                    self.plan, self._key(above), above.label, clipped_content, content,
                    blend_mode_as_one(above), above.opacity, self._place())
        if is_base(layer):
            return content
        if is_filter(layer):
            return self._replace(layer, key, content, below)
        if is_adjustment(layer):
            return add_clipped(
                self.plan, key, layer.label, content, below, layer.blend_mode, layer.opacity, self._place())
        return add_blend(
            self.plan, key, layer.label, content, below, blend_mode_as_one(layer), layer.opacity,
            self._place())

    def _replace(self, layer, key, filtered, below):
        """Show the result of a filter in the place of what it was made from."""
        mask = self._mask(layer)
        if layer.blend_mode != 'MIX':
            filtered = LayerColor(
                add_mix(self.plan, f"{key}/mode", layer.label, layer.blend_mode, 1.0, below.color, filtered.color,
                        self._place()), filtered.alpha)
        if mask is None and layer.opacity == 1.0:
            return filtered
        return add_fade(self.plan, key, layer.label, filtered, below, layer.opacity, mask, self._place())

    def _content(self, layer, below):
        """The color of a layer with its mask applied, before it is blended. Only adjustments use `below`.

        The mask of a filter is left out, because a filter takes the place of `below`.
        """
        if is_base(layer):
            return self.base or self.base_inputs()
        if is_folder(layer):
            content = self.add(layer.inputs[CONTENTS], below=None)
        elif is_filter(layer):
            self.filtered[layer.name] = below
            return layer.add_shader_nodes(self.plan, self._key(layer), self._place()) if below is not None else None
        elif is_adjustment(layer):
            if below is None:
                return None
            content = source_of(layer).add_adjustment(self.plan, self._key(layer), below.color, self._place())
        else:
            content = self._paint(source_of(layer))
        mask = self._mask(layer)
        if content is None or mask is None:
            return content
        masked = self.plan.add_node(
            f"{self._key(layer)}/masked", "ShaderNodeMath", properties={"operation": 'MULTIPLY'},
            inputs={"Value": content.alpha, "Value_001": mask}, location=self._place())
        return LayerColor(content.color, Output(masked, "Value"))

    def _paint(self, source):
        """What a layer shows on its own. Linked layers use the same shader nodes, so they add no image texture."""
        if source is None:
            return None
        if source.name not in self.shown:
            self.shown[source.name] = source.add_shader_nodes(self.plan, self._key(source), self._place())
        return self.shown[source.name]

    def _mask(self, layer):
        mask = mask_of(layer)
        if mask is None or mask.mute:
            return None
        value = mask.add_shader_nodes(self.plan, self._key(mask), self._place())
        self.masks.append(value)
        return value

    def _key(self, node):
        return f"{self.channel.identifier}/{node.name}"

    def _place(self):
        x = self.x
        self.x += COLUMN
        return x, self.y


def _holds_filter(folder):
    """Whether a folder has a filter that is not in a folder inside it. That filter changes only this folder."""
    return any(is_filter(layer) and not layer.mute and not layer.clip for layer in layers(folder.inputs[CONTENTS]))
