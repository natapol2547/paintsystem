"""A stand-in for Blender's layout, so panels can be drawn and checked without a window."""
from types import FunctionType, MethodType, SimpleNamespace

import bpy

API = bpy.types.UILayout.bl_rna
ICONS = API.functions["label"].parameters["icon"].enum_items


class Layout:
    """Accepts what Blender's layout accepts, and records the text and buttons that were drawn."""

    def __init__(self, record, open_panels, context=None):
        self.record = record
        self.context = context
        self.open_panels = open_panels

    def __setattr__(self, name, value):
        assert name in {"record", "open_panels", "context"} or name in API.properties, f"layout has no {name}"
        object.__setattr__(self, name, value)

    def __getattr__(self, name):
        assert name in API.functions, f"layout has no {name}()"
        parameters = API.functions[name].parameters

        def call(*args, **kwargs):
            for argument, value in kwargs.items():
                assert argument in parameters, f"{name}() has no {argument}"
                if argument == "icon":
                    assert value in ICONS, f"no icon called {value}"
            return self._draw(name, args, kwargs)

        return call

    def _child(self):
        return Layout(self.record, self.open_panels, self.context)

    def _draw(self, name, args, kwargs):
        text = kwargs.get("text")
        if name in {"row", "column", "box", "split", "grid_flow", "column_flow"}:
            return self._child()
        if name in {"prop", "prop_search", "template_ID", "template_ID_preview", "template_color_picker",
                    "template_palette", "prop_enum"}:
            owner, prop = args[:2]
            assert owner is not None and prop in owner.bl_rna.properties, f"{owner} has no {prop}"
            if name == "prop_search":
                assert args[3] in args[2].bl_rna.properties
            for operator in (kwargs.get("new"), kwargs.get("open")):
                assert operator is None or _operator(operator)
            text = getattr(owner, prop) if prop == "label" else prop
        elif name in {"operator", "operator_menu_enum", "operator_enum"}:
            properties = _operator(args[0])
            assert name == "operator" or args[1] in properties.properties
            self.record.append(text or properties.name)
            return OperatorProperties(properties)
        elif name in {"menu", "popover"}:
            idname = args[0] if args else kwargs["panel"]
            assert hasattr(bpy.types, idname), f"no menu called {idname}"
        elif name == "panel":
            is_open = args[0] in self.open_panels or not kwargs.get("default_closed", False)
            return self._child(), self._child() if is_open else None
        elif name == "template_list":
            return self._draw_list(*args, **kwargs)
        elif name == "icon":
            assert args[0] is not None
            return 1
        elif name == "label" and args:
            raise AssertionError("label() takes no positional arguments")
        if text:
            self.record.append(text)
        return None

    def _draw_list(self, list_type, _list_id, data, prop, active_data, active_prop, **_kwargs):
        assert active_prop in active_data.bl_rna.properties
        cls = getattr(bpy.types, list_type)
        items = getattr(data, prop)
        ui_list = stand_in(cls, bitflag_filter_item=1 << 30, filter_name="")
        flags, order = [True] * len(items), range(len(items))  # what Blender does for lists without this function
        if hasattr(cls, "filter_items"):
            flags, order = ui_list.filter_items(self.context, data, prop)
            assert sorted(order) == list(range(len(items)))
        for _position, item, flag in sorted(zip(order, items, flags), key=lambda entry: entry[0]):
            if flag:
                line = []
                layout = Layout(line, self.open_panels, self.context)
                ui_list.draw_item(self.context, layout, data, item, 0, active_data, active_prop, 0, flag)
                self.record.append(" | ".join(line))


class OperatorProperties:
    def __init__(self, properties):
        object.__setattr__(self, "properties", properties)

    def __setattr__(self, name, value):
        assert name in self.properties.properties, f"{self.properties.identifier} has no {name}"


def _operator(idname):
    module, name = idname.split(".")
    return getattr(getattr(bpy.ops, module), name).get_rna_type()


def stand_in(cls, **attributes):
    """An object with the methods of a panel, menu or list that Blender itself did not create."""
    class StandIn:
        def __getattr__(self, name):
            value = getattr(cls, name)
            return MethodType(value, self) if isinstance(value, FunctionType) else value

    instance = StandIn()
    instance.__dict__.update(attributes)
    return instance


class Context:
    """The real context, with a sidebar of a given width."""

    def __init__(self, width=300):
        self.region = SimpleNamespace(width=width)
        self.preferences = SimpleNamespace(
            system=SimpleNamespace(ui_scale=1.0),  # 0 without a window
            view=bpy.context.preferences.view)

    def __getattr__(self, name):
        return getattr(bpy.context, name)


def draw(cls, width=300, open_panels=()):
    """Draw a panel or menu and return the texts it shows."""
    record = []
    context = Context(width)
    layout = Layout(record, set(open_panels), context)
    panel = stand_in(cls, layout=layout)
    window = bpy.context.window_manager.windows[0]
    area = next(area for area in window.screen.areas if area.type == 'VIEW_3D')
    with bpy.context.temp_override(window=window, area=area):
        for name in ("draw_header", "draw_header_preset", "draw"):
            if isinstance(getattr(cls, name, None), FunctionType):
                getattr(panel, name)(context)
    return record


def draw_node(node):
    """Draw what is on a node and return the texts it shows."""
    record = []
    type(node).draw_buttons(node, bpy.context, Layout(record, set()))
    return record
