from paint_system.nodes import LAYER_NODES
from paint_system.nodes.linked_layer import PaintSystemLinkedLayerNode
from paint_system.ui import icons, node_headers
from paint_system.ui.layers import type_icon
from paint_system.ui.node_headers import _Box


def test_every_type_of_layer_has_a_color(tree):
    for cls in LAYER_NODES:
        if cls is not PaintSystemLinkedLayerNode:
            name = type_icon(tree.nodes.new(cls.bl_idname))
            assert name in node_headers.COLORS
            assert (icons.FOLDER / f"{name}.png").exists()


def test_linked_layers_have_the_color_of_their_source(tree):
    paint = tree.nodes.new("PaintSystemImageLayerNode")
    linked = tree.nodes.new("PaintSystemLinkedLayerNode")
    assert node_headers._color(linked) == node_headers.NEUTRAL
    tree.links.new(paint.outputs["Layer"], linked.inputs["Layer"])
    assert node_headers._color(linked) == node_headers._color(paint) != node_headers.NEUTRAL


def test_parts_beside_another_node():
    header = _Box(0, 0, 10, 2)
    assert header.without(_Box(20, 0, 30, 2)) == [header]
    assert header.without(_Box(4, -5, 6, 5)) == [(0, 0, 4, 2), (6, 0, 10, 2)]
    assert header.without(_Box(-1, -1, 11, 3)) == []
    assert sum((right - left) * (top - bottom) for left, bottom, right, top in header.without(_Box(4, 1, 6, 5))) == 18
