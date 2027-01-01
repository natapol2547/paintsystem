"""Makes a shader node group match a plan, writing only what differs."""
from ..nodes.plan import GROUP_INPUT, GROUP_OUTPUT, ObjectRotation

KEY = "paint_system_key"
SOCKETS = "paint_system_sockets"


def apply(plan, group):
    """Returns the group's nodes by key."""
    identifiers = _apply_sockets(plan, group)
    nodes = _apply_nodes(plan, group, identifiers)
    _apply_links(plan, group, nodes, identifiers)
    return nodes


def _assign(owner, name, value):
    current = getattr(owner, name)
    if isinstance(value, float):
        same = abs(current - value) < 1e-6
    elif isinstance(value, tuple):
        same = all(abs(a - b) < 1e-6 for a, b in zip(current, value, strict=True))
    else:
        same = current == value
    if not same:
        setattr(owner, name, value)


def _apply_sockets(plan, group):
    """Returns the identifier of each planned socket.

    Sockets are matched by key, so renaming a channel keeps the material's links.
    """
    interface = group.interface
    saved = dict(group.get(SOCKETS, {}))
    planned = {socket.key: socket for socket in plan.sockets}
    items = {}
    for item in list(interface.items_tree):
        key = next((key for key, identifier in saved.items() if identifier == item.identifier), None)
        if key in planned and item.socket_type == planned[key].type:
            items[key] = item.identifier
        else:
            interface.remove(item)

    for socket in plan.sockets:
        if socket.key not in items:
            item = interface.new_socket(socket.name, in_out=socket.in_out, socket_type=socket.type)
            items[socket.key] = item.identifier

    def find(socket):
        return next(item for item in interface.items_tree if item.identifier == items[socket.key])

    # Blender always lists outputs before inputs.
    for index, socket in enumerate(sorted(plan.sockets, key=lambda socket: socket.in_out == 'INPUT')):
        if find(socket).index != index:
            interface.move(find(socket), index)
        item = find(socket)
        _assign(item, "name", socket.name)
        if socket.default is not None:
            _assign(item, "default_value", socket.default)
        if socket.limits is not None:
            _assign(item, "min_value", socket.limits[0])
            _assign(item, "max_value", socket.limits[1])

    if saved != items:
        group[SOCKETS] = items
    return items


def _apply_nodes(plan, group, identifiers):
    """Returns the group's nodes by key, in the order of the plan.

    Cycles in Blender 4 evaluates nodes in this order. If a layer comes before the ones below it,
    it holds every image at once and runs out of memory at about 50 layers.
    """
    existing = {}
    planned_nodes = iter(plan.nodes.values())
    expected = next(planned_nodes, None)
    for node in list(group.nodes):
        if expected is not None and (node.get(KEY), node.bl_idname) == (expected.key, expected.type):
            existing[expected.key] = node
            expected = next(planned_nodes, None)
        else:
            group.nodes.remove(node)

    for key, planned in plan.nodes.items():
        node = existing.get(key)
        if node is None:
            node = existing[key] = group.nodes.new(planned.type)
            node[KEY] = key
        _assign(node, "label", planned.label)
        _assign(node, "location", planned.location)
        for name, value in planned.properties.items():
            _assign(node, name, value)
        for name, value in planned.values.items():
            socket = _socket(node.inputs, key, name, identifiers)
            if isinstance(value, ObjectRotation):
                _follow_rotation(socket, value.object)
            else:
                _assign(socket, "default_value", value)
    return existing


def _follow_rotation(socket, obj):
    """Drive a rotation input with that of an object. Removing the node removes the drivers."""
    path = socket.path_from_id("default_value")
    animation = socket.id_data.animation_data
    for index, axis in enumerate("XYZ"):
        curve = animation.drivers.find(path, index=index) if animation is not None else None
        if curve is None:
            curve = socket.driver_add("default_value", index)
            curve.driver.type = 'SUM'  # needs no Python, which Blender blocks in files from others
            variable = curve.driver.variables.new()
            variable.type = 'TRANSFORMS'
            variable.targets[0].transform_type = f"ROT_{axis}"
            variable.targets[0].rotation_mode = 'XYZ'
        _assign(curve.driver.variables[0].targets[0], "id", obj)


def _socket(sockets, node_key, name, identifiers):
    if node_key in (GROUP_INPUT, GROUP_OUTPUT):
        name = identifiers[name]
    for socket in sockets:
        if socket.identifier == name:
            return socket
    return sockets[name]


def _apply_links(plan, group, nodes, identifiers):
    wanted = {}
    for (node_key, name), source in plan.links.items():
        to_socket = _socket(nodes[node_key].inputs, node_key, name, identifiers)
        from_socket = _socket(nodes[source.node].outputs, source.node, source.socket, identifiers)
        wanted[to_socket] = from_socket

    for link in list(group.links):
        if wanted.get(link.to_socket) == link.from_socket:
            del wanted[link.to_socket]
        else:
            group.links.remove(link)
    for to_socket, from_socket in wanted.items():
        group.links.new(from_socket, to_socket)
