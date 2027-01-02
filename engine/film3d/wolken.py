"""Rechnet einzelne Wolken als echte Volumen und speichert sie als Bilder mit Transparenz (wolke_0.png …).
Die Szenen stellen sie als Karten in den Raum, das spart Minuten je Bild. Aufruf: python wolken.py ZIEL"""
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from szene_teile import knoten  # noqa: E402


def eine(ziel, i, form, schwelle, sonne):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.samples, s.cycles.use_denoising, s.cycles.volume_bounces, s.cycles.max_bounces = 48, True, 5, 8
    s.render.film_transparent = True
    s.render.resolution_x, s.render.resolution_y = 720, 480
    s.view_settings.view_transform = "Standard"
    s.render.image_settings.color_mode, s.render.image_settings.color_depth = "RGBA", "16"
    w = bpy.data.worlds.new("w"); s.world = w; w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (.30, .40, .58, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = .55
    bpy.ops.mesh.primitive_cube_add(size=2)
    o = bpy.context.object
    o.scale = (1.5, 1, 1)
    m = bpy.data.materials.new("wolke"); m.use_nodes = True
    n, l, f = knoten(m)
    n.clear()
    co, ma, no, se = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeMapping"), n.new("ShaderNodeTexNoise"), n.new("ShaderNodeVectorMath")
    ma.inputs["Location"].default_value = (i * 7.3, i * 3.1, 0)
    ma.inputs["Scale"].default_value = (1.5, 1, 1)
    l.new(co.outputs["Object"], ma.inputs[0]); l.new(ma.outputs[0], no.inputs["Vector"])
    no.inputs["Scale"].default_value, no.inputs["Detail"].default_value, no.inputs["Roughness"].default_value = 1.7, 8, .58
    ab = n.new("ShaderNodeMapping"); ab.inputs["Scale"].default_value = form
    l.new(co.outputs["Object"], ab.inputs[0])
    se.operation = "LENGTH"; l.new(ab.outputs[0], se.inputs[0])
    hut = f("SUBTRACT", 1, f("POWER", se.outputs["Value"], 1.6))
    d = f("MAXIMUM", f("SUBTRACT", f("ADD", f("MULTIPLY", hut, .55), f("MULTIPLY", f("SUBTRACT", no.outputs["Fac"], .5), 1.9)), schwelle), 0)
    d = f("MULTIPLY", f("MINIMUM", f("MULTIPLY", d, 5), 1), f("MAXIMUM", f("MINIMUM", f("MULTIPLY", hut, 3), 1), 0))
    v = n.new("ShaderNodeVolumePrincipled")
    v.inputs["Color"].default_value, v.inputs["Anisotropy"].default_value = (.96, .96, .97, 1), .45
    l.new(f("MULTIPLY", d, 11), v.inputs["Density"])
    au = n.new("ShaderNodeOutputMaterial"); l.new(v.outputs[0], au.inputs["Volume"])
    o.data.materials.append(m)
    li = bpy.data.lights.new("s", "SUN"); li.energy, li.color, li.angle = 5.5, (1, .76, .52), .02
    lo = bpy.data.objects.new("s", li); s.collection.objects.link(lo); lo.rotation_euler = sonne
    c = bpy.data.objects.new("c", bpy.data.cameras.new("c")); s.collection.objects.link(c); s.camera = c
    c.data.type, c.data.ortho_scale = "ORTHO", 3.1
    c.location, c.rotation_euler = (0, -6, 0), (math.pi / 2, 0, 0)
    s.render.filepath = os.path.join(ziel, f"wolke_{i}.png")
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    os.makedirs(sys.argv[1], exist_ok=True)
    for i, (form, sch) in enumerate((((.95, 1.1, 1.3), .12), ((.9, 1.1, 1.7), .15), ((1, 1.1, 1.2), .2), ((.9, 1, 2.2), .22), ((.95, 1, 1.5), .1))):
        eine(sys.argv[1], i, form, sch, (math.radians(62), 0, math.radians(75)))
