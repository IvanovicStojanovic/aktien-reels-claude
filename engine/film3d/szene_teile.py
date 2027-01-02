"""Bausteine der Filmszenen, die nicht Modell und nicht Gelände sind: Explosion aus Volumendaten, Wolken."""
import os

import bpy


def knoten(m):
    """Rechenhelfer für Shader: f("MULTIPLY", a, b) gibt den Ausgang zurück."""
    n, l = m.node_tree.nodes, m.node_tree.links

    def f(op, *w):
        k = n.new("ShaderNodeMath")
        k.operation = op
        for i, v in enumerate(w):
            if isinstance(v, (int, float)):
                k.inputs[i].default_value = v
            else:
                l.new(v, k.inputs[i])
        return k.outputs[0]
    return n, l, f


def explosion(ordner, gross):
    """Volumen aus explosion.py, gross = Kantenlänge in Metern, Ursprung am Boden in der Mitte."""
    v = bpy.data.volumes.new("explosion")
    o = bpy.data.objects.new("explosion", v)
    bpy.context.collection.objects.link(o)
    o.scale = (gross,) * 3
    m = bpy.data.materials.new("explosion")
    m.use_nodes = True
    n, l, f = knoten(m)
    n.clear()
    d, h = n.new("ShaderNodeAttribute"), n.new("ShaderNodeAttribute")
    d.attribute_name, h.attribute_name = "density", "flame"
    co = n.new("ShaderNodeTexCoord")
    no = n.new("ShaderNodeTexNoise")   # feine Ballen, die das Gitter nicht auflöst
    no.inputs["Scale"].default_value, no.inputs["Detail"].default_value, no.inputs["Roughness"].default_value = 17, 7, .68
    l.new(co.outputs["Object"], no.inputs["Vector"])
    fein = f("SUBTRACT", no.outputs["Fac"], .5)
    dichte = f("MAXIMUM", f("SUBTRACT", f("ADD", d.outputs["Fac"], f("MULTIPLY", fein, 1.5)), .17), 0)
    dichte = f("MULTIPLY", dichte, f("MINIMUM", f("MULTIPLY", d.outputs["Fac"], 8), 1))
    glut = f("MAXIMUM", f("SUBTRACT", f("ADD", h.outputs["Fac"], f("MULTIPLY", fein, 1.7)), .22), 0)
    glut = f("MULTIPLY", glut, f("MINIMUM", f("MULTIPLY", h.outputs["Fac"], 8), 1))
    ra = n.new("ShaderNodeValToRGB")
    e = ra.color_ramp.elements
    e[0].position, e[0].color = 0, (.25, .012, .001, 1)
    e[1].position, e[1].color = 1, (1, .62, .25, 1)
    for p, c in ((.25, (.9, .09, .008, 1)), (.6, (1, .27, .035, 1))):
        z = e.new(p); z.color = c
    l.new(glut, ra.inputs[0])
    p = n.new("ShaderNodeVolumePrincipled")
    p.inputs["Color"].default_value = (.52, .43, .35, 1)
    p.inputs["Density Attribute"].default_value = ""
    p.inputs["Anisotropy"].default_value = .25
    l.new(f("MULTIPLY", dichte, 75.0), p.inputs["Density"])
    l.new(ra.outputs[0], p.inputs["Emission Color"])
    l.new(f("MULTIPLY", f("POWER", glut, 1.6), 170.0), p.inputs["Emission Strength"])
    au = n.new("ShaderNodeOutputMaterial")
    l.new(p.outputs[0], au.inputs["Volume"])
    v.materials.append(m)
    v.render.step_size = .012 * gross
    return o


def explosion_bild(o, ordner, b):
    b = max(1, min(int(b), len(os.listdir(ordner))))
    o.data.filepath = os.path.join(ordner, f"{b:04d}.vdb")
    o.data.grids.load()


def wolken(ordner, orte, hell=1.0):
    """Wolkenkarten an (x, y, z, Breite). Nahe der Kamera lösen sie sich auf. Zurück: Objekte, je Bild zur Kamera drehen."""
    stoffe = []
    for i in range(5):
        m = bpy.data.materials.new(f"wolke{i}")
        m.use_nodes = True
        n, l, f = knoten(m)
        n.clear()
        b = n.new("ShaderNodeTexImage")
        b.image = bpy.data.images.load(os.path.join(ordner, f"wolke_{i}.png"))
        b.extension = "CLIP"
        ca = n.new("ShaderNodeCameraData")
        nah = f("MINIMUM", f("MAXIMUM", f("DIVIDE", f("SUBTRACT", ca.outputs["View Distance"], 12), 90), 0), 1)
        em, tr, mi, au = (n.new("ShaderNode" + k) for k in ("Emission", "BsdfTransparent", "MixShader", "OutputMaterial"))
        em.inputs[1].default_value = hell
        fern = f("SUBTRACT", 1, f("EXPONENT", f("DIVIDE", ca.outputs["View Distance"], -9000)))
        wa = n.new("ShaderNodeMix"); wa.data_type = "RGBA"   # Ferne Wolken verschwimmen im Dunst
        wa.inputs["B"].default_value = (.74, .60, .50, 1)
        l.new(fern, wa.inputs["Factor"]); l.new(b.outputs["Color"], wa.inputs["A"]); l.new(wa.outputs["Result"], em.inputs[0])
        l.new(f("MULTIPLY", b.outputs["Alpha"], nah), mi.inputs[0])
        l.new(tr.outputs[0], mi.inputs[1]); l.new(em.outputs[0], mi.inputs[2]); l.new(mi.outputs[0], au.inputs[0])
        stoffe.append(m)
    aus = []
    for i, (x, y, z, b) in enumerate(orte):
        me = bpy.data.meshes.new("karte")
        me.from_pydata([(-.5, -.333, 0), (.5, -.333, 0), (.5, .333, 0), (-.5, .333, 0)], [], [(0, 1, 2, 3)])
        uv = me.uv_layers.new()
        for k, p in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
            uv.data[k].uv = (1 - p[0], p[1]) if i % 3 == 1 else p
        me.materials.append(stoffe[i % 5])
        o = bpy.data.objects.new("karte", me)
        bpy.context.collection.objects.link(o)
        o.location, o.scale = (x, y, z), (b, b, b)
        o.visible_shadow = False
        aus.append(o)
    return aus


def wirbelschleppe(eltern, orte, laenge=16):
    """Dünne Kondensstreifen an den Flügelspitzen."""
    import modelle
    m = bpy.data.materials.new("streifen")
    m.use_nodes = True
    n, l, f = knoten(m)
    n.clear()
    co, se, lw = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeSeparateXYZ"), n.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = .4
    l.new(co.outputs["Object"], se.inputs[0])
    u = f("DIVIDE", f("MULTIPLY", se.outputs["X"], -1), laenge)
    al = f("MULTIPLY", f("MULTIPLY", f("MAXIMUM", f("SUBTRACT", 1, u), 0), .5), f("POWER", f("SUBTRACT", 1, lw.outputs["Facing"]), 2))
    em, tr, mi, au = (n.new("ShaderNode" + k) for k in ("Emission", "BsdfTransparent", "MixShader", "OutputMaterial"))
    em.inputs[0].default_value = (1, .88, .76, 1)
    l.new(al, mi.inputs[0]); l.new(tr.outputs[0], mi.inputs[1]); l.new(em.outputs[0], mi.inputs[2]); l.new(mi.outputs[0], au.inputs[0])
    for p in orte:
        o = modelle.rumpf("streifen", [(0, .02, .02, 0, -.02, 2, 2), (-laenge * .3, .09, .09, 0, -.09, 2, 2), (-laenge, .2, .2, 0, -.2, 2, 2)], m, zu=(False, False))
        o.location = p
        o.visible_shadow = False
        o.parent = eltern
