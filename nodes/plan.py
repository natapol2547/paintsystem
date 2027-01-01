"""A plain description of a shader node group. Nothing here touches Blender data."""
from dataclasses import dataclass, field
from typing import Any, NamedTuple

GROUP_INPUT = "group_input"
GROUP_OUTPUT = "group_output"


class Output(NamedTuple):
    """An output of a planned node, used as the source of a link."""
    node: str
    socket: str


class ObjectRotation(NamedTuple):
    """The rotation of an object in the scene, as the value of an input that keeps following it."""
    object: Any


class LayerColor(NamedTuple):
    """What a layer shows. Each part is an `Output` or a constant value."""
    color: Any
    alpha: Any


@dataclass
class Socket:
    """An input or output of the group. The key stays the same when the name changes."""
    key: str
    name: str
    in_out: str
    type: str
    default: Any = None
    limits: tuple = None


@dataclass
class Node:
    key: str
    type: str
    label: str = ""
    properties: dict = field(default_factory=dict)
    values: dict = field(default_factory=dict)
    location: tuple = (0.0, 0.0)


@dataclass
class Plan:
    sockets: list = field(default_factory=list)
    nodes: dict = field(default_factory=dict)
    links: dict = field(default_factory=dict)

    def add_socket(self, key, name, in_out, type, default=None, limits=None):
        self.sockets.append(Socket(key, name, in_out, type, default, limits))

    def add_node(self, key, type, label="", properties=None, inputs=None, location=(0.0, 0.0)):
        """Add a node. An input is either a value or the `Output` that feeds it."""
        node = Node(key, type, label, properties or {}, location=location)
        self.nodes[key] = node
        for socket, value in (inputs or {}).items():
            if isinstance(value, Output):
                self.links[key, socket] = value
            else:
                node.values[socket] = value
        return key

    def part(self, *keys):
        """A plan of only these nodes and the ones they need, in the same order."""
        found = set()
        waiting = list(keys)
        sources = {}
        for (key, _socket), source in self.links.items():
            sources.setdefault(key, []).append(source.node)
        while waiting:
            key = waiting.pop()
            if key not in found:
                found.add(key)
                waiting += sources.get(key, [])
        return Plan(
            list(self.sockets), {key: node for key, node in self.nodes.items() if key in found},
            {(key, socket): source for (key, socket), source in self.links.items() if key in found})


def add_uv_map(plan, key, uv_map, location):
    """Add the node that selects a UV map. An empty name is the one marked for rendering."""
    x, y = location
    return Output(plan.add_node(
        f"{key}/uv", "ShaderNodeUVMap", properties={"uv_map": uv_map}, location=(x - 200.0, y - 200.0)), "UV")


def add_image(plan, key, image, vector, location, extension='REPEAT', interpolation='Linear'):
    """Add an image texture. The extension says what it shows outside of the image."""
    return plan.add_node(
        f"{key}/image", "ShaderNodeTexImage",
        properties={"image": image, "extension": extension, "interpolation": interpolation},
        inputs={"Vector": vector}, location=location)
