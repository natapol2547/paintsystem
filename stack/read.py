from ..nodes.common import BELOW, RESULT


def linked_node(socket):
    """The node feeding an input, looking through reroutes, or None."""
    seen = set()
    while socket.is_linked:
        link = socket.links[0]
        if link.is_muted or not link.is_valid:
            return None
        node = link.from_node
        if node.bl_idname != "NodeReroute":
            return node
        if node.name in seen:
            return None
        seen.add(node.name)
        socket = node.inputs[0]
    return None


def layers(channel_output):
    """The nodes of a channel's stack, top layer first."""
    found = []
    node = linked_node(channel_output.inputs[RESULT])
    while node is not None and node not in found:
        found.append(node)
        below = node.inputs.get(BELOW)
        node = linked_node(below) if below is not None else None
    return found


def channel_outputs(tree):
    return [node for node in tree.nodes if node.bl_idname == "PaintSystemChannelOutputNode"]
