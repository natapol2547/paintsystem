# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful, but
# WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTIBILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
# General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <http://www.gnu.org/licenses/>.

from . import bake, compiler, live, material, nodes, operators, paint, stack, ui, version_2

bl_info = {
    "name": "Paint System",
    "author": "Tawan Sunflower, PinkNinjaa, @blastframe",
    "description": "",
    "blender": (4, 2, 0),
    "version": (3, 0, 0),
    "location": "View3D > Sidebar > Paint System",
    "warning": "",
    "category": "Paint",
    'support': 'COMMUNITY',
    "tracker_url": "https://github.com/natapol2547/paintsystem"
}

bl_info_copy = bl_info.copy()


def register():
    nodes.register()
    stack.register()
    compiler.register()
    material.register()
    live.register()  # before paint, which stores the images when a file is saved
    paint.register()
    bake.register()
    version_2.register()
    operators.register()
    ui.register()


def unregister():
    ui.unregister()
    operators.unregister()
    version_2.unregister()
    bake.unregister()
    paint.unregister()
    live.unregister()
    material.unregister()
    compiler.unregister()
    stack.unregister()
    nodes.unregister()
