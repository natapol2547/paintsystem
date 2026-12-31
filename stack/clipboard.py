"""The layers that Copy remembers. Pasting reads them again, so it includes changes made in between."""
import bpy

_copied = []  # the tree's session_uid and the name of each layer, top first


def copy(layers):
    _copied[:] = [(layer.id_data.session_uid, layer.name) for layer in layers]


def copied_layers():
    """The copied layers that still exist, top first."""
    trees = {tree.session_uid: tree for tree in bpy.data.node_groups}
    found = [trees[uid].nodes.get(name) for uid, name in _copied if uid in trees]
    return [layer for layer in found if layer is not None]
