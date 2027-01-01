"""Turns a Paint System tree into a plan for its shader node group."""
from ..nodes.channel_output import alpha_socket
from ..nodes.common import RESULT
from ..nodes.folder import CONTENTS, PASS_THROUGH
from ..nodes.plan import GROUP_INPUT, GROUP_OUTPUT, LayerColor, Output, Plan, add_image, add_uv_map
from ..stack.read import (
    blend_mode_as_one, channel_outputs, is_adjustment, is_base, is_folder, layers, mask_of, source_of)
from .blend import CLEAR, add_blend, add_clipped, add_fade

COLUMN = 300.0
ROW = -600.0


def socket_key(channel, part, in_out):
    """The key of a channel's "color" or "alpha" socket on the shader group."""
    return f"{channel.name}/{part}/{in_out.lower()}"


def build_plan(tree):
    plan = Plan()
    plan.add_node(GROUP_INPUT, "NodeGroupInput", location=(-300.0, 0.0))
    results = {}
    shown = {}
    width = 0.0
    for index, channel in enumerate(channel_outputs(tree)):
        _add_channel_sockets(plan, channel)
        stack = _Stack(plan, channel, shown, y=index * ROW)
        if channel.is_baked():
            color, alpha = stack.add_bake()
        else:
            color, alpha = stack.add(channel.inputs[RESULT], below=None) or (CLEAR, 0.0)
        results[socket_key(channel, "color", 'OUTPUT')] = color
        if channel.use_alpha:
            results[socket_key(channel, "alpha", 'OUTPUT')] = alpha
        width = max(width, stack.x)
    plan.add_node(GROUP_OUTPUT, "NodeGroupOutput", inputs=results, location=(width, 0.0))
    return plan


def plan_layers(channel):
    """A plan of only the layers of one channel, also while it shows its baked image."""
    plan = Plan()
    _Stack(plan, channel, {}, y=0.0).add(channel.inputs[RESULT], below=None)
    return plan


def _add_channel_sockets(plan, channel):
    name = channel.channel_name
    for in_out in ('OUTPUT', 'INPUT'):
        is_input = in_out == 'INPUT'
        plan.add_socket(
            socket_key(channel, "color", in_out), name, in_out, "NodeSocketColor",
            default=(1.0, 1.0, 1.0, 1.0) if is_input else None)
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

    def add_bake(self):
        """Show the baked image of the channel."""
        key = f"{self.channel.name}/bake"
        place = self._place()
        vector = add_uv_map(self.plan, key, self.channel.bake_uv_map, place)
        texture = add_image(self.plan, key, self.channel.bake_image, vector, place)
        return LayerColor(Output(texture, "Color"), Output(texture, "Alpha"))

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
        if is_folder(layer) and layer.blend_mode == PASS_THROUGH and not clipped:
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
            if clipped_content is not None:
                content = add_clipped(
                    self.plan, self._key(above), above.label, clipped_content, content,
                    blend_mode_as_one(above), above.opacity, self._place())
        if is_base(layer):
            return content
        if is_adjustment(layer):
            return add_clipped(
                self.plan, key, layer.label, content, below, layer.blend_mode, layer.opacity, self._place())
        return add_blend(
            self.plan, key, layer.label, content, below, blend_mode_as_one(layer), layer.opacity,
            self._place())

    def _content(self, layer, below):
        """The color of a layer with its mask applied, before it is blended. Only adjustments use `below`."""
        if is_base(layer):
            alpha = Output(GROUP_INPUT, socket_key(self.channel, "alpha", 'INPUT'))
            return LayerColor(
                Output(GROUP_INPUT, socket_key(self.channel, "color", 'INPUT')),
                alpha if self.channel.use_alpha else 1.0)
        if is_folder(layer):
            content = self.add(layer.inputs[CONTENTS], below=None)
        elif is_adjustment(layer):
            if below is None:
                return None
            color = source_of(layer).add_adjustment(self.plan, self._key(layer), below.color, self._place())
            content = LayerColor(color, 1.0)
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
        return mask.add_shader_nodes(self.plan, self._key(mask), self._place())

    def _key(self, node):
        return f"{self.channel.name}/{node.name}"

    def _place(self):
        x = self.x
        self.x += COLUMN
        return x, self.y
