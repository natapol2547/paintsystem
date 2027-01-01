"""The nodes that Paint System 2 made for a layer. The label of each says what it does."""


class Parts:
    """The nodes of a layer by label, and the outputs that are blended onto the layers below."""

    def __init__(self, tree):
        self.nodes = {node.label: node for node in tree.nodes if node.label}
        self.color = self.source("mix_rgb", "B_Color")
        self.alpha = self.source("pre_mix", "Over Alpha")

    def source(self, label, name):
        """The output that feeds an input of a node, or None."""
        return source_of(self.nodes[label], name) if label in self.nodes else None


def source_of(node, name):
    """The output that feeds the input with an identifier or a name, or None."""
    socket = next((socket for socket in node.inputs if socket.identifier == name), None) or node.inputs.get(name)
    return socket.links[0].from_socket if socket is not None and socket.is_linked else None
