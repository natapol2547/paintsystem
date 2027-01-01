"""The 3D view that the artist looks through: where it puts a decal, and how it projects an image."""
from typing import Any, NamedTuple

from mathutils import Matrix, Vector


class View(NamedTuple):
    matrix: Any  # from the scene to the view, where -Z is forward
    window: Any  # from the view to the frame, where X and Y go from -1 to 1
    aspect: float  # width of the frame divided by its height


def find_view(context):
    """The 3D view of the context, or else another one in the window. Returns its space and region, or None."""
    areas = [context.area, *context.screen.areas] if context.screen is not None else []
    for area in areas:
        if area is not None and area.type == 'VIEW_3D':
            regions = [region for region in area.regions if region.type == 'WINDOW']
            return area.spaces.active, regions[-1]  # in quad view, the last one is the perspective view
    return None


def read(context):
    """What the 3D view shows now. In a camera view, that is the frame of the camera."""
    space, region = find_view(context)
    view = space.region_3d
    camera = space.camera if space.use_local_camera else context.scene.camera
    if view.view_perspective != 'CAMERA' or camera is None or camera.type != 'CAMERA':
        return View(view.view_matrix.copy(), view.window_matrix.copy(), region.width / region.height)
    render = context.scene.render
    width = render.resolution_x * render.pixel_aspect_x
    height = render.resolution_y * render.pixel_aspect_y
    window = camera.calc_matrix_camera(
        context.evaluated_depsgraph_get(), x=render.resolution_x, y=render.resolution_y,
        scale_x=render.pixel_aspect_x, scale_y=render.pixel_aspect_y)
    return View(camera.matrix_world.normalized().inverted(), window, width / height)


def projection(view, obj, image_aspect):
    """The two matrices of a projection (see `HasCoordinates`) with the whole image in the middle of the frame."""
    width = min(1.0, image_aspect / view.aspect)
    height = min(1.0, view.aspect / image_aspect)
    to_image = Matrix.Translation((0.5, 0.5, 0.0)) @ Matrix.Diagonal((0.5 / width, 0.5 / height, 1.0, 1.0))
    return view.matrix @ obj.matrix_world, to_image @ view.window


def look_through(context, obj, matrix, window):
    """Move the 3D view to where a projection comes from, and let it turn around the mesh from there."""
    space, region = find_view(context)
    view = space.region_3d
    location, rotation, _scale = matrix.inverted_safe().decompose()
    forward = rotation @ Vector((0.0, 0.0, -1.0))
    distance = (obj.matrix_world @ _center(obj) - location).dot(forward)
    view.view_rotation = rotation
    if window[3][2]:
        view.view_perspective = 'PERSP'
        view.view_distance = distance if distance > 0.0 else view.view_distance
        view.view_location = location + forward * view.view_distance
    else:
        # An orthographic view has no place of its own. Its zoom is the distance: with a sensor of 36 mm, the
        # longer side of the region shows 2 * 36 / lens of it. Here the image fills the view as far as it fits.
        pixel = max(1.0 / window[0][0] / region.width, 1.0 / window[1][1] / region.height)
        view.view_perspective = 'ORTHO'
        view.view_distance = pixel * max(region.width, region.height) * space.lens / 72.0
        view.view_location = location + forward * distance


def _center(obj):
    return sum((Vector(corner) for corner in obj.bound_box), Vector()) / 8.0


def surface_point(view, obj):
    """The place on a mesh in the middle of a view. If the view misses it, the one toward its center."""
    to_object = obj.matrix_world.inverted_safe()
    to_scene = view.matrix.inverted_safe()
    center = _center(obj)
    eye = to_object @ to_scene.translation
    forward = to_object.to_3x3() @ to_scene.to_3x3() @ Vector((0.0, 0.0, -1.0))
    for direction in (forward, center - eye):
        is_hit, place, _normal, _face = obj.ray_cast(eye, direction)
        if is_hit:
            return obj.matrix_world @ place
    return obj.matrix_world @ center
