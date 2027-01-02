"""Gelände, Wolken und Dunst für die Filmszenen. Alles selbst gerechnet, keine fremden Bilder."""
import math

import bpy
import numpy as np


def rauschen(x, y, saat):
    """Gradientenrauschen mit Ableitung."""
    xi, yi = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    u, v = x - xi, y - yi

    def zufall(i, j):
        h = (i * 374761393 + j * 668265263 + saat * 1274126177) & 0xffffffff
        h = ((h ^ (h >> 13)) * 1274126177) & 0xffffffff
        return ((h ^ (h >> 16)) & 0xffff) / 65535.0
    a, b, c, d = zufall(xi, yi), zufall(xi + 1, yi), zufall(xi, yi + 1), zufall(xi + 1, yi + 1)
    su, sv = u * u * u * (u * (u * 6 - 15) + 10), v * v * v * (v * (v * 6 - 15) + 10)
    du, dv = 30 * u * u * (u * (u - 2) + 1), 30 * v * v * (v * (v - 2) + 1)
    k1, k2, k4 = b - a, c - a, a - b - c + d
    return a + k1 * su + k2 * sv + k4 * su * sv, du * (k1 + k4 * sv), dv * (k2 + k4 * su)


def hoehen(n, groesse, saat=3):
    """Gebirge mit ausgewaschenen Hängen (die Steigung dämpft die feineren Lagen) und flachen Tälern. 0..1"""
    g = np.linspace(0, groesse, n)
    x, y = np.meshgrid(g, g, indexing="ij")
    wx = rauschen(x * .7, y * .7, saat + 50)[0] * .9
    wy = rauschen(x * .7 + 9, y * .7, saat + 51)[0] * .9
    px, py = x + wx, y + wy
    h, dx, dy, amp = np.zeros_like(x), np.zeros_like(x), np.zeros_like(x), 1.0
    for i in range(11):
        r, rx, ry = rauschen(px, py, saat + i)
        if 1 <= i < 7:   # Grate
            s = np.sign(r - .5)
            r, rx, ry = 1 - np.abs(2 * r - 1), -2 * s * rx, -2 * s * ry
        dx, dy = dx + rx * amp * .55, dy + ry * amp * .55
        h += amp * (r - (.5 if i else .3)) / (1 + .9 * (dx * dx + dy * dy))
        amp *= .5
        px, py = 1.62 * px - 1.18 * py + 3.1, 1.18 * px + 1.62 * py + 7.7
    h -= np.percentile(h, 22)
    tief = h < .0
    h = np.where(tief, h * .12, h)
    return np.clip(h / np.percentile(h, 99.5), -.1, 1.15)


def dunst(m, farbe_von, staerke):
    """Luftperspektive: je weiter weg, desto mehr Himmelsfarbe."""
    n, l = m.node_tree.nodes, m.node_tree.links
    aus = next(k for k in n if k.type == "OUTPUT_MATERIAL")
    alt = aus.inputs[0].links[0].from_socket
    ca, mu, ex, su = n.new("ShaderNodeCameraData"), n.new("ShaderNodeMath"), n.new("ShaderNodeMath"), n.new("ShaderNodeMath")
    mu.operation, ex.operation, su.operation = "MULTIPLY", "EXPONENT", "SUBTRACT"
    mu.inputs[1].default_value = -1 / staerke
    su.inputs[0].default_value = 1
    em, mi = n.new("ShaderNodeEmission"), n.new("ShaderNodeMixShader")
    em.inputs[0].default_value = (*farbe_von, 1)
    l.new(ca.outputs["View Distance"], mu.inputs[0]); l.new(mu.outputs[0], ex.inputs[0]); l.new(ex.outputs[0], su.inputs[1])
    l.new(su.outputs[0], mi.inputs[0]); l.new(alt, mi.inputs[1]); l.new(em.outputs[0], mi.inputs[2])
    l.new(mi.outputs[0], aus.inputs[0])


def gelaende(n=1400, km=36.0, hoch=1900.0, saat=3, dunstfarbe=(.66, .54, .45), sicht=21000, lage=7.0):
    h = hoehen(n, lage, saat)
    g = (np.linspace(-.5, .5, n) * km * 1000).astype(np.float32)
    x, y = np.meshgrid(g, g, indexing="ij")
    co = np.stack([x, y, (h * hoch).astype(np.float32)], -1).reshape(-1, 3)
    i = np.arange(n * n).reshape(n, n)
    fl = np.stack([i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]], -1).reshape(-1, 4)
    me = bpy.data.meshes.new("gelaende")
    me.vertices.add(len(co)); me.vertices.foreach_set("co", co.ravel())
    me.loops.add(fl.size); me.loops.foreach_set("vertex_index", fl.ravel().astype(np.int32))
    me.polygons.add(len(fl)); me.polygons.foreach_set("loop_start", np.arange(0, fl.size, 4, dtype=np.int32))
    me.update(); me.shade_smooth()
    o = bpy.data.objects.new("gelaende", me)
    bpy.context.collection.objects.link(o)
    m = bpy.data.materials.new("wueste")
    m.use_nodes = True
    k, l = m.node_tree.nodes, m.node_tree.links
    b = k["Principled BSDF"]
    b.inputs["Roughness"].default_value = .95
    b.inputs["Specular IOR Level"].default_value = .1
    ge, se = k.new("ShaderNodeNewGeometry"), k.new("ShaderNodeSeparateXYZ")
    l.new(ge.outputs["Normal"], se.inputs[0])
    no = k.new("ShaderNodeTexNoise")
    no.inputs["Scale"].default_value, no.inputs["Detail"].default_value, no.inputs["Roughness"].default_value = .004, 12, .68
    l.new(ge.outputs["Position"], no.inputs["Vector"])
    ad = k.new("ShaderNodeMath"); ad.operation = "MULTIPLY_ADD"
    ad.inputs[1].default_value, ad.inputs[2].default_value = .5, -.25
    l.new(no.outputs["Fac"], ad.inputs[0])
    a2 = k.new("ShaderNodeMath"); l.new(se.outputs["Z"], a2.inputs[0]); l.new(ad.outputs[0], a2.inputs[1])
    ra = k.new("ShaderNodeValToRGB")
    e = ra.color_ramp.elements
    e[0].position, e[0].color = .5, (.075, .045, .032, 1)
    e[1].position, e[1].color = .99, (.40, .27, .165, 1)
    z = e.new(.8); z.color = (.19, .115, .072, 1)
    l.new(a2.outputs[0], ra.inputs[0]); l.new(ra.outputs[0], b.inputs["Base Color"])
    bu = k.new("ShaderNodeBump")
    bu.inputs["Strength"].default_value, bu.inputs["Distance"].default_value = .9, 30
    l.new(no.outputs["Fac"], bu.inputs["Height"]); l.new(bu.outputs["Normal"], b.inputs["Normal"])
    dunst(m, dunstfarbe, sicht)
    me.materials.append(m)
    # Ebene bis zum Horizont, damit am Rand des Geländes kein Loch ist
    bpy.ops.mesh.primitive_circle_add(vertices=64, radius=75000, fill_type="NGON", location=(0, 0, float(h.min()) * hoch - 4))
    bpy.context.object.data.materials.append(m)
    return o, h


def himmel(hoehe=12, drehung=60, staerke=.16):
    w = bpy.data.worlds.new("himmel")
    bpy.context.scene.world = w
    w.use_nodes = True
    n = w.node_tree
    s = n.nodes.new("ShaderNodeTexSky")
    s.sky_type = "MULTIPLE_SCATTERING"
    s.sun_elevation, s.sun_rotation = math.radians(hoehe), math.radians(drehung)
    s.sun_disc = False
    s.aerosol_density = 2.2
    n.links.new(s.outputs[0], n.nodes["Background"].inputs[0])
    # unter dem Horizont bleibt die Farbe des Horizonts, sonst steht dort ein blauer Streifen
    co, se, mx, zu = (n.nodes.new("ShaderNode" + k) for k in ("TexCoord", "SeparateXYZ", "Math", "CombineXYZ"))
    mx.operation = "MAXIMUM"; mx.inputs[1].default_value = .012
    n.links.new(co.outputs["Generated"], se.inputs[0]); n.links.new(se.outputs["Z"], mx.inputs[0])
    for a in "XY":
        n.links.new(se.outputs[a], zu.inputs[a])
    n.links.new(mx.outputs[0], zu.inputs["Z"]); n.links.new(zu.outputs[0], s.inputs["Vector"])
    n.nodes["Background"].inputs[1].default_value = staerke
    li = bpy.data.lights.new("sonne", "SUN")
    li.energy, li.angle, li.color = 6.5, math.radians(.6), (1, .74, .47)
    o = bpy.data.objects.new("sonne", li)
    bpy.context.collection.objects.link(o)
    # Nishita: Drehung 0 = +Y, im Uhrzeigersinn
    a, e = math.radians(drehung), math.radians(hoehe)
    from mathutils import Vector
    zu = Vector((math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)))
    o.rotation_euler = zu.to_track_quat("Z", "Y").to_euler()
    return o, zu
