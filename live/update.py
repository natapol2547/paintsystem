"""Keeps the images of filters and live bakes up to date while the layers that they are made from change.

While something changes, each of them shows a preview, as large as this computer can make between two movements of the
brush. The full size follows as soon as nothing has changed for a moment.
"""
import time
import traceback
from dataclasses import dataclass

import bpy
from bpy.app.handlers import persistent

from ..material import find
from ..nodes import changes
from ..nodes.channel import PaintSystemChannel
from ..nodes.tree import is_paint_system_tree
from ..stack.read import is_filter
from . import borders, passes, result

PAUSE = 0.4  # seconds without a change before the full size is made
PAUSE_BEFORE_BAKE = 1.0
SLOW_BAKE = 2.0  # seconds. Longer ones wait for the Update button, because Blender stands still meanwhile
PREVIEW_TIME = 0.015  # seconds that a preview should take
SMALLEST_PREVIEW = 128
RENDER_WAIT = 20.0  # seconds

_STROKES = {'PAINT_OT_image_paint'}
_MOVES = {'TRANSFORM_OT_translate', 'TRANSFORM_OT_rotate', 'TRANSFORM_OT_resize'}


@dataclass
class _Job:
    """An image that is out of date."""
    fingerprint: str
    is_asked: bool = False  # with the Update button, which also allows slow bakes
    is_previewed: bool = False
    obstacle: str = ""  # why it has to wait


_jobs = {}  # by tree and owner
_changed = 0.0  # when something last changed
_unread = set()  # trees that may have changed
_undone = False  # Undo can bring old pixels back anywhere
_painted = set()  # images that were painted on
_uses = {}  # for each tree with such images, what they are made from
_sides = {}  # the side of the last preview of each image
_errors = {}  # by tree and owner: the fingerprint that failed, and why
_is_writing = False
_is_render_waiting = False
_is_painting = False  # when the timer last ran
_due = 0.0  # when the timer runs next
_draw_handlers = []


def warning(owner):
    """What the artist has to know about the image of a filter layer or a channel, or an empty string."""
    key = _key(owner)
    if key in _jobs:
        return _jobs[key].obstacle
    if key in _errors:
        return _errors[key][1]
    recipe = _recipe_of(owner)
    if recipe is None or recipe.result.image is None:
        return ""
    if recipe.result.painted_since or recipe.result.fingerprint != recipe.fingerprint:
        if not recipe.result.auto_update:
            return "Press Update"
        if owner.id_data.session_uid in _unread:
            return ""
        return "Bake again (slow to update)" if recipe.is_bake() else "Press Update (slow to bake)"
    return "Not updated with the camera" if result.follows_camera(recipe) else ""


def update_layer(layer):
    """Make the result of a filter layer again right now, with everything that it is made from.

    Returns why that failed, or an empty string.
    """
    recipe = _recipe_of(layer)
    if recipe is not None:
        result.forget_pictures(recipe)
        _errors.pop(_key(layer), None)
        _jobs[_key(layer)] = _Job(recipe.fingerprint, is_asked=True)
    if layer.result.image is not None:
        _painted.add(layer.result.image.session_uid)  # for the filters above
    _work(finish=True)
    return _jobs[_key(layer)].obstacle if _key(layer) in _jobs else _errors.get(_key(layer), ("", ""))[1]


def mark_up_to_date(channel):
    """Note that the baked image of a channel looks like its layers, because Cycles has just made it."""
    recipe = _recipe_of(channel)
    if recipe is not None:
        _remember(recipe)


@persistent
def finish(*_args):
    """Make everything in full size that is still waiting."""
    if _unread or _painted or _undone or _jobs:
        _work(finish=True)


def _key(owner):
    kind = 'CHANNEL' if isinstance(owner, PaintSystemChannel) else 'LAYER'
    return owner.id_data.session_uid, kind, owner.identifier if kind == 'CHANNEL' else owner.name


def _recipe_of(owner):
    """What the image of a filter layer or a channel is made from, or None if it shows nothing."""
    recipes = (recipe for channel in owner.id_data.channels for recipe in result.read(channel))
    return next((recipe for recipe in recipes if recipe.owner == owner), None)


def _trees():
    return [tree for tree in bpy.data.node_groups if is_paint_system_tree(tree) and tree.library is None and (
        any(map(is_filter, tree.nodes)) or any(channel.bake.image is not None for channel in tree.channels))]


def _start():
    """Update as soon as Blender is idle, also when the timer is waiting for a pause."""
    global _due
    now = time.perf_counter()
    is_waiting = bpy.app.timers.is_registered(_on_timer)
    if bpy.app.background or is_waiting and _due <= now:
        return
    if is_waiting:
        bpy.app.timers.unregister(_on_timer)
    bpy.app.timers.register(_on_timer, first_interval=0.0)
    _due = now


def _on_timer():
    global _due, _is_render_waiting
    is_last_chance = _is_render_waiting
    try:
        delay = _work(finish=is_last_chance)
        _due = time.perf_counter() + (delay or 0.0)
        return delay
    except Exception:  # without this, Blender would stop the timer for good
        traceback.print_exc()
        _jobs.clear()
        return None
    finally:
        if is_last_chance:
            _is_render_waiting = False


def _work(finish=False):
    """Make previews or one result in full size. Returns the seconds until the next time, or None."""
    global _changed, _is_painting
    if bpy.app.background:
        return None
    if bpy.app.is_job_running('RENDER') and not finish:
        return 0.5
    modal = {
        operator.bl_idname for window in bpy.context.window_manager.windows for operator in window.modal_operators}
    stroke = bool(modal & _STROKES)
    if stroke:
        _painted.update(image.session_uid for image in _canvases())
    now = time.perf_counter()
    recipes = _read_changes()
    if stroke or _is_painting or any(not job.is_previewed for job in _jobs.values()):
        _changed = now  # also when the stroke has just ended, because Blender still has to report it
    _is_painting = stroke
    if not _jobs:
        return None
    if not finish:
        _make_previews(recipes)
        if stroke:
            return max(0.02, 1.5 * (time.perf_counter() - now))
    for recipe in recipes:
        job = _jobs.get(_key(recipe.owner))
        if job is None:
            continue
        seconds = result.bake_seconds(recipe)
        obstacle = _obstacle(recipe, seconds)
        if obstacle:
            job.obstacle = obstacle
            continue
        delay = _make_in_full(recipe, job, seconds, finish, is_moving=bool(modal & _MOVES))
        if delay is not None or not finish:
            return delay or 0.0  # after one image, let Blender draw
        if _unread:
            return _work(finish=True)
    for key in _jobs.keys() - {_key(recipe.owner) for recipe in recipes}:  # the layer is gone or hidden now
        del _jobs[key]
    if _unread:
        return 0.0
    return 0.5 if _jobs else None


def _make_in_full(recipe, job, seconds, finish, is_moving):
    """Returns how many seconds to wait first, or None once that image is done."""
    bakes = seconds is None or seconds > 0.0 and (job.is_asked or seconds < SLOW_BAKE)
    if not finish:
        waiting = _changed + (PAUSE_BEFORE_BAKE if bakes else PAUSE) - time.perf_counter()
        if waiting > 0.0:
            return waiting
        if bakes and is_moving:
            return 0.5
    if _make(recipe, recipe.size, bakes):
        _remember(recipe, is_up_to_date=bakes or seconds == 0.0)
    if job.obstacle:
        _painted.add(recipe.result.image.session_uid)  # the filters above did not wait
    del _jobs[_key(recipe.owner)]
    return None


def _obstacle(recipe, seconds):
    """Why an image can't be made now, or an empty string. `seconds` is how long it has to bake."""
    if bpy.context.mode == 'EDIT_MESH' and (seconds != 0.0 or result.waits_for_mesh(recipe)):
        return "Leave Edit Mode to update"
    return "Turn on the Cycles add-on" if seconds != 0.0 and "cycles" not in bpy.context.preferences.addons else ""


def _read_changes():
    """Find the images that are out of date. Returns the recipes of all trees that have some, lowest first."""
    global _undone
    recipes = []
    for tree in _trees():
        uid = tree.session_uid
        is_read = uid in _uses and uid not in _unread and not _undone and not _uses[uid] & _painted
        if is_read and not any(key[0] == uid for key in _jobs):
            continue
        found = [recipe for channel in tree.channels for recipe in result.read(channel)]
        _uses[uid] = _everything_used(found)
        if not is_read:
            _find_jobs(found)
        recipes += found
    if _painted:
        result.forget_painted(_painted)
    _unread.clear()
    _painted.clear()
    _undone = False
    return recipes


def _find_jobs(recipes):
    changed = set(_painted)
    for recipe in recipes:
        made = recipe.result
        key = _key(recipe.owner)
        job = _jobs.get(key)
        known = {made.fingerprint, _errors.get(key, ("", ""))[0]} if job is None else {job.fingerprint}
        is_painted = _undone or any(used.session_uid in changed for used in recipe.uses)
        if recipe.fingerprint in known and not is_painted:
            continue
        if made.auto_update or job is not None:
            _jobs[key] = _Job(recipe.fingerprint, is_asked=job is not None and job.is_asked)
            if made.image is not None:
                changed.add(made.image.session_uid)
        elif is_painted and not _undone and not made.painted_since:
            made.painted_since = True
            _redraw()


def _everything_used(recipes):
    """What can change the images, as session_uids."""
    found = {used.session_uid for recipe in recipes for used in recipe.uses}
    for recipe in recipes:
        if recipe.material is not None:
            group = find.group_node(recipe.material).node_tree
            found |= {block.session_uid for block in (recipe.material, recipe.material.node_tree, group)}
        if any(isinstance(used, bpy.types.Object) for used in recipe.uses):
            found |= {mesh.session_uid for mesh in recipe.meshes}
    return found


def _make_previews(recipes):
    for recipe in recipes:
        key = _key(recipe.owner)
        job = _jobs.get(key)
        if job is None or job.is_previewed:
            continue
        job.is_previewed = True
        if recipe.is_bake() and not recipe.channel.use_bake:
            continue  # nobody sees it
        if _obstacle(recipe, result.bake_seconds(recipe)):
            continue  # a small picture would stay for too long
        largest = max(recipe.size)
        side = min(_sides.get(key, 512), largest)
        size = tuple(max(round(length * side / largest), 1) for length in recipe.size)
        is_ready = result.has_seam_map(recipe)
        started = time.perf_counter()
        is_made = _make(recipe, size, bakes=False)
        seconds = time.perf_counter() - started
        if is_made and size == recipe.size and result.bake_seconds(recipe) == 0.0:
            _remember(recipe)
            del _jobs[key]
        if not is_ready:
            continue  # the next preview won't have to make the seam map
        # Half the side takes about a quarter of the time.
        if seconds > 2.0 * PREVIEW_TIME:
            _sides[key] = max(side // 2, SMALLEST_PREVIEW)
        elif seconds < PREVIEW_TIME / 2.0 and side < largest:
            _sides[key] = side * 2


def _remember(recipe, is_up_to_date=True):
    """Note what the image in full size was made from."""
    recipe.result.fingerprint = recipe.fingerprint
    recipe.result.painted_since = not is_up_to_date


def _make(recipe, size, bakes):
    """Make an image and show it. Returns whether that worked."""
    global _is_writing
    key = _key(recipe.owner)
    is_first = not recipe.result.fingerprint
    _is_writing = True
    try:
        is_made = result.make(recipe, size, bakes)
        _errors.pop(key, None)
    except Exception as error:
        traceback.print_exc()
        _errors[key] = recipe.fingerprint, str(error)
        return False
    finally:
        _is_writing = False
    if is_made and is_first:
        _unread.add(recipe.channel.id_data.session_uid)  # from now on, everything above a filter shows its image
    _redraw()
    return is_made


def _redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in {'VIEW_3D', 'IMAGE_EDITOR', 'NODE_EDITOR'}:
                area.tag_redraw()


def _canvases():
    """The images that a stroke can be on."""
    settings = bpy.context.scene.tool_settings.image_paint
    found = {settings.canvas}
    for window in bpy.context.window_manager.windows:
        found |= {
            area.spaces.active.image for area in window.screen.areas
            if area.type == 'IMAGE_EDITOR' and area.spaces.active.ui_mode == 'PAINT'}
    return found - {None}


def _on_draw():
    """A stroke sends no updates until it ends, but it does draw the view again."""
    if not _uses or _is_painting and bpy.app.timers.is_registered(_on_timer):
        return
    context = bpy.context
    if not any(operator.bl_idname in _STROKES for window in context.window_manager.windows
               for operator in window.modal_operators):
        return
    painted = {image.session_uid for image in _canvases()}
    if any(painted & uses for uses in _uses.values()):
        _start()


def _on_tree_change(tree):
    if not _is_writing:
        _unread.add(tree.session_uid)
        _start()


@persistent
def _on_update(_scene, depsgraph):
    if not _uses:
        return
    results = [node.result for tree in _trees() for node in tree.nodes if is_filter(node)]
    results += [channel.bake for tree in _trees() for channel in tree.channels]
    updated = {update.id.original for update in depsgraph.updates}
    uids = {block.session_uid for block in updated}
    uids -= {result.image.session_uid for result in results if result.image is not None}
    for update in depsgraph.updates:
        if update.is_updated_geometry:
            uids |= _on_mesh_change(update.id.original)
    trees = {uid for uid, uses in _uses.items() if uses & uids}
    if not trees:
        return
    _unread.update(trees)
    _painted.update(
        block.session_uid for block in updated
        if isinstance(block, bpy.types.Image) and block.is_dirty and block.session_uid in uids)
    kinds = {type(block) for block in updated}
    if bpy.types.ShaderNodeTree in kinds and bpy.types.Material not in kinds:
        # An image was reloaded. Blender only tells which node groups show it.
        _painted.update(*(_uses[uid] for uid in trees))
    _start()


def _on_mesh_change(block):
    """Returns the materials that can look different, as session_uids."""
    if isinstance(block, bpy.types.Mesh):
        borders.forget(block)
    if isinstance(block, bpy.types.Object) and block.type == 'MESH':
        return {slot.material.session_uid for slot in block.material_slots if slot.material is not None}
    return set()


@persistent
def _on_undo(*_args):
    global _undone
    _undone = True
    borders.clear()
    _start()


@persistent
def _on_load(*_args):
    _forget()
    _unread.update(tree.session_uid for tree in _trees())
    if _unread:
        _start()


@persistent
def _on_render(*_args):
    """Finish before a render. One that runs next to the window can't draw here, so it waits for the timer."""
    global _is_render_waiting
    if not bpy.app.is_job_running('RENDER'):
        finish()
    elif _jobs or _unread or _painted or _undone:
        _is_render_waiting = True
        started = time.perf_counter()
        while _is_render_waiting and time.perf_counter() - started < RENDER_WAIT:
            time.sleep(0.02)
        _is_render_waiting = False


def _forget():
    global _undone
    _undone = False
    for state in (_jobs, _unread, _painted, _uses, _sides, _errors):
        state.clear()
    result.clear()


_handlers = (
    (bpy.app.handlers.depsgraph_update_post, _on_update),
    (bpy.app.handlers.undo_post, _on_undo),
    (bpy.app.handlers.redo_post, _on_undo),
    (bpy.app.handlers.load_post, _on_load),
    (bpy.app.handlers.save_pre, finish),
    (bpy.app.handlers.render_init, _on_render),
)


def register():
    changes.subscribe(_on_tree_change)
    for handlers, function in _handlers:
        handlers.append(function)
    for space in (bpy.types.SpaceView3D, bpy.types.SpaceImageEditor):
        _draw_handlers.append((space, space.draw_handler_add(_on_draw, (), 'WINDOW', 'POST_PIXEL')))


def unregister():
    for space, handler in _draw_handlers:
        space.draw_handler_remove(handler, 'WINDOW')
    _draw_handlers.clear()
    for handlers, function in _handlers:
        handlers.remove(function)
    changes.unsubscribe(_on_tree_change)
    if bpy.app.timers.is_registered(_on_timer):
        bpy.app.timers.unregister(_on_timer)
    _forget()
    passes.clear()
