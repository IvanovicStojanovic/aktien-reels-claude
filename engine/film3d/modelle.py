"""3D-Modelle für die Filmszenen (Blender): Kampfflugzeug und Bombe. x = vorn, y = links, z = oben, Meter."""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector


def mat(name, farbe=(.5, .5, .5), rau=.5, metall=0.0, licht=None, staerke=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*farbe, 1)
    b.inputs["Roughness"].default_value = rau
    b.inputs["Metallic"].default_value = metall
    if licht:
        b.inputs["Emission Color"].default_value = (*licht, 1)
        b.inputs["Emission Strength"].default_value = staerke
    return m


def lack(name, farbe, gross=1.1):
    """Mattgrauer Lack mit Blechfugen, leicht verschiedenen Feldern und Schlieren."""
    m = mat(name, farbe, .42, .35)
    n, l = m.node_tree.nodes, m.node_tree.links
    b = n["Principled BSDF"]
    co = n.new("ShaderNodeTexCoord")
    br = n.new("ShaderNodeTexBrick")
    br.offset, br.offset_frequency, br.squash = .37, 2, 1.3
    br.inputs["Scale"].default_value = gross
    br.inputs["Mortar Size"].default_value = .006
    br.inputs["Mortar Smooth"].default_value = .3
    br.inputs["Brick Width"].default_value = 1.3
    br.inputs["Row Height"].default_value = .62
    br.inputs["Color1"].default_value = (*[c * .88 for c in farbe], 1)
    br.inputs["Color2"].default_value = (*[c * 1.13 for c in farbe], 1)
    br.inputs["Mortar"].default_value = (*[c * .35 for c in farbe], 1)
    l.new(co.outputs["Object"], br.inputs["Vector"])
    ma = n.new("ShaderNodeMapping")
    ma.inputs["Scale"].default_value = (.35, 2.2, 2.2)
    l.new(co.outputs["Object"], ma.inputs["Vector"])
    no = n.new("ShaderNodeTexNoise")
    no.inputs["Scale"].default_value, no.inputs["Detail"].default_value = 1.6, 9
    l.new(ma.outputs["Vector"], no.inputs["Vector"])
    ra = n.new("ShaderNodeMapRange")
    ra.inputs["From Min"].default_value, ra.inputs["From Max"].default_value = .3, .7
    ra.inputs["To Min"].default_value, ra.inputs["To Max"].default_value = .68, 1.15
    l.new(no.outputs["Fac"], ra.inputs["Value"])
    mi = n.new("ShaderNodeVectorMath")
    mi.operation = "SCALE"
    l.new(br.outputs["Color"], mi.inputs[0])
    l.new(ra.outputs["Result"], mi.inputs["Scale"])
    l.new(mi.outputs["Vector"], b.inputs["Base Color"])
    r2 = n.new("ShaderNodeMapRange")
    r2.inputs["To Min"].default_value, r2.inputs["To Max"].default_value = .3, .58
    l.new(no.outputs["Fac"], r2.inputs["Value"])
    l.new(r2.outputs["Result"], b.inputs["Roughness"])
    bu = n.new("ShaderNodeBump")
    bu.inputs["Strength"].default_value, bu.inputs["Distance"].default_value = .5, .02
    bu.invert = True
    l.new(br.outputs["Fac"], bu.inputs["Height"])
    l.new(bu.outputs["Normal"], b.inputs["Normal"])
    return m


def objekt(name, punkte, flaechen, material, glatt=True, kante=35):
    me = bpy.data.meshes.new(name)
    me.from_pydata(punkte, [], flaechen)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    if glatt:
        me.shade_smooth()
        me.set_sharp_from_angle(angle=math.radians(kante))
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    me.materials.append(material)
    return o


def weich(werte, n):
    """Catmull-Rom durch die Spanten: aus wenigen Zeilen wird ein glatter Rumpf."""
    aus = []
    for i in range(len(werte) - 1):
        p0, p1, p2, p3 = (werte[min(max(k, 0), len(werte) - 1)] for k in (i - 1, i, i + 1, i + 2))
        for j in range(n):
            t = j / n
            aus.append([.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t
                              + (3 * b - a - 3 * c + d) * t ** 3) for a, b, c, d in zip(p0, p1, p2, p3)])
    return aus + [list(werte[-1])]


def rumpf(name, spanten, material, y0=0.0, n=14, fein=6, zu=(True, True), kante=35):
    """Spant = (x, halbe Breite, z oben, z Kante, z unten, Exponent oben, Exponent unten)."""
    pk, fl = [], []
    sp = weich(spanten, fein)
    for x, w, zo, zk, zu_, eo, eu in sp:
        for k in range(4 * n):
            a = 2 * math.pi * k / (4 * n)
            c, s = math.cos(a), math.sin(a)
            e = eo if s >= 0 else eu
            h = (zo - zk) if s >= 0 else (zk - zu_)
            pk.append((x, y0 + max(w, .002) * math.copysign(abs(c) ** (2 / e), c),
                       zk + h * math.copysign(abs(s) ** (2 / e), s)))
    m = 4 * n
    for i in range(len(sp) - 1):
        fl += [(i * m + k, i * m + (k + 1) % m, (i + 1) * m + (k + 1) % m, (i + 1) * m + k) for k in range(m)]
    if zu[0]:
        fl.append(tuple(range(m)))
    if zu[1]:
        fl.append(tuple((len(sp) - 1) * m + k for k in range(m)))
    return objekt(name, pk, fl, material, kante=kante)


PROFIL = [(0, 0), (.01, .22), (.05, .5), (.15, .82), (.35, 1), (.6, .82), (.85, .36), (1, .03)]


def fluegel(name, innen, aussen, material, dicke=(.05, .035)):
    """innen/aussen = (Vorderkante, Hinterkante) als Punkte; Dicke senkrecht zur Fläche."""
    (a, b), (c, d) = [[Vector(p) for p in s] for s in (innen, aussen)]
    nn = (b - a).cross(c - a).normalized()
    pk, fl = [], []
    for (v, h), dk in (((a, b), dicke[0]), ((c, d), dicke[1])):
        t = (h - v).length * dk / 2
        rund = [(u, z) for u, z in PROFIL] + [(u, -z) for u, z in reversed(PROFIL[1:])]
        pk += [v + (h - v) * u + nn * z * t for u, z in rund]
    m = len(pk) // 2
    fl = [(k, (k + 1) % m, m + (k + 1) % m, m + k) for k in range(m)] + [tuple(range(m)), tuple(range(m, 2 * m))]
    return objekt(name, pk, fl, material, kante=50)


def quader(name, mitte, mass, material):
    o = objekt(name, [(x * mass[0] / 2, y * mass[1] / 2, z * mass[2] / 2) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)],
               [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], material, glatt=False)
    o.location = mitte
    return o


def unter(eltern, *kinder):
    for k in kinder:
        k.parent = eltern


SCHACHT = (1.5, -2.9)   # Bombenschacht von x bis x


def flugzeug():
    """Tarnkappen-Kampfflugzeug mit zwei Bombenschächten. Zurück: (Wurzel, Klappen [(Objekt, Seite)], Triebwerksglut)."""
    w = bpy.data.objects.new("flugzeug", None)
    bpy.context.collection.objects.link(w)
    la = lack("lack", (.095, .105, .117))
    hell = lack("lack_kante", (.15, .162, .175), 1.6)
    dunkel = mat("dunkel", (.006, .006, .007), .8)
    dunkel.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0
    innen = mat("schacht", (.55, .56, .53), .55)
    stahl = mat("stahl", (.13, .115, .1), .3, 1)

    koerper = rumpf("rumpf", [
        (7.9, .02, -.05, -.10, -.13, 2, 2), (7.3, .27, .16, -.11, -.33, 2, 2), (6.4, .55, .40, -.10, -.56, 2, 2),
        (5.2, .80, .62, -.05, -.74, 2, 2.1), (4.0, .98, .80, .0, -.84, 2, 2.3), (2.8, 1.12, .92, .05, -.9, 2, 2.6),
        (1.6, 1.60, .96, .08, -.93, 2.1, 3.4), (.2, 1.84, .96, .12, -.95, 2.2, 3.8), (-1.6, 1.86, .92, .14, -.95, 2.2, 3.8),
        (-3.2, 1.66, .84, .14, -.88, 2.2, 3.2), (-4.6, 1.2, .76, .10, -.72, 2.1, 2.4), (-5.6, .80, .70, .04, -.62, 2, 2),
        (-6.1, .66, .68, .03, -.62, 2, 2)], la)
    # Schächte ausschneiden
    for s in (1, -1):
        q = quader("schnitt", ((SCHACHT[0] + SCHACHT[1]) / 2, s * .78, -.75), (SCHACHT[0] - SCHACHT[1], 1.02, 1.0), innen)
        mo = koerper.modifiers.new("schacht", "BOOLEAN")
        mo.object, mo.operation, mo.solver = q, "DIFFERENCE", "EXACT"
        mo.material_mode = "TRANSFER"
        q.hide_render = True
        q.display_type = "WIRE"
        unter(w, q)
    teile = [koerper]
    for s in (1, -1):
        # Lufteinlass mit schräger Lippe
        ein = rumpf("einlass", [(3.55, .40, .56, .0, -.66, 4, 4), (2.6, .46, .62, .0, -.76, 4, 4), (1.2, .52, .66, .05, -.84, 4, 4),
                                (-.6, .5, .62, .1, -.84, 3.4, 4), (-2.6, .36, .5, .12, -.72, 3, 3)], la, y0=s * 1.36)
        for v in ein.data.vertices:
            v.co.x -= max(0, v.co.x - 2.2) * (.55 * (abs(v.co.y) - 1.0) + .25 * (.3 - v.co.z))
        mund = rumpf("mund", [(3.60, .33, .48, .0, -.58, 4, 4), (2.9, .33, .48, .0, -.58, 4, 4)], dunkel, y0=s * 1.36, fein=2)
        for v in mund.data.vertices:
            v.co.x -= max(0, v.co.x - 2.2) * (.55 * (abs(v.co.y) - 1.0) + .25 * (.3 - v.co.z))
        teile += [ein, mund]
        # Vorflügelwurzel, Tragfläche, Ruder, Leitwerke
        teile.append(fluegel("wurzel", [(3.0, s * 1.2, .12), (-3.9, s * 1.2, .12)], [(1.15, s * 1.95, .12), (-3.9, s * 1.95, .12)], la, (.045, .06)))
        teile.append(fluegel("tragflaeche", [(1.15, s * 1.9, .12), (-3.05, s * 1.9, .12)], [(-1.35, s * 5.35, .06), (-2.45, s * 5.35, .06)], la, (.055, .05)))
        teile.append(fluegel("klappe", [(-3.02, s * 1.95, .12), (-3.95, s * 1.95, .08)], [(-2.5, s * 5.0, .06), (-3.1, s * 5.0, .04)], hell, (.14, .12)))
        teile.append(rumpf("ausleger", [(-2.4, .30, .42, .08, -.30, 3, 3), (-4.5, .36, .36, .08, -.32, 3, 3), (-6.3, .24, .20, .08, -.08, 3, 3)], la, y0=s * 1.28))
        teile.append(fluegel("hoehenruder", [(-4.25, s * 1.45, .08), (-6.95, s * 1.45, .08)], [(-5.75, s * 3.45, .05), (-7.0, s * 3.45, .05)], la, (.045, .04)))
        teile.append(fluegel("seitenleitwerk", [(-2.55, s * 1.22, .35), (-5.2, s * 1.22, .35)], [(-4.15, s * 2.12, 2.65), (-5.55, s * 2.12, 2.65)], la, (.05, .04)))
        teile.append(fluegel("seitenruder", [(-5.2, s * 1.24, .5), (-5.75, s * 1.24, .5)], [(-5.52, s * 2.08, 2.5), (-5.95, s * 2.08, 2.5)], hell, (.14, .1)))
    # Kanzel: getöntes Glas, Rahmen
    glas = mat("glas", (.05, .034, .012), .04, .75)
    glas.node_tree.nodes["Principled BSDF"].inputs["Coat Weight"].default_value = 1
    teile.append(rumpf("kanzel", [(6.15, .03, .44, .40, .2, 2, 2), (5.6, .36, .80, .48, .2, 2, 2), (4.8, .52, 1.12, .55, .2, 2, 2),
                                  (3.9, .55, 1.24, .6, .2, 2, 2), (3.0, .5, 1.16, .65, .2, 2, 2), (2.2, .36, 1.0, .7, .2, 2, 2)], glas))
    teile.append(rumpf("ruecken", [(2.75, .50, 1.13, .68, .2, 2, 2), (2.0, .52, 1.12, .7, .2, 2, 2), (.6, .55, 1.04, .7, .2, 2, 2), (-2.5, .45, .86, .6, .2, 2, 2)], la))
    teile.append(rumpf("buegel", [(4.95, .525, 1.09, .55, .2, 2, 2), (4.82, .54, 1.14, .55, .2, 2, 2)], la, fein=1))
    teile.append(rumpf("auge", [(6.75, .03, -.5, -.53, -.56, 2, 2), (6.5, .15, -.48, -.55, -.74, 3, 3), (6.1, .15, -.5, -.6, -.76, 3, 3), (5.9, .05, -.55, -.6, -.68, 3, 3)], glas))
    # Düse mit Lamellen, Glut und Flamme
    pk, fl = [], []
    for i, (x, r, r2) in enumerate(((-6.0, .64, .54), (-6.55, .60, .50), (-7.15, .47, .44))):
        for k in range(60):
            a = 2 * math.pi * k / 60
            z = .018 * (1 if k % 4 < 3 else -1.2)
            pk.append((x - (.07 if i == 2 and k % 4 in (1, 2) else 0), (r + z) * math.cos(a), .03 + (r + z) * math.sin(a)))
    for i, (x, r2) in enumerate(((-7.12, .43), (-6.3, .5))):
        pk += [(x, r2 * math.cos(2 * math.pi * k / 60), .03 + r2 * math.sin(2 * math.pi * k / 60)) for k in range(60)]
    for i in range(4):
        fl += [(i * 60 + k, i * 60 + (k + 1) % 60, (i + 1) * 60 + (k + 1) % 60, (i + 1) * 60 + k) for k in range(60)]
    teile.append(objekt("duese", pk, fl, stahl, kante=20))
    glut = mat("glut", (0, 0, 0), .6, 0, (1, .30, .07), 9)
    teile.append(objekt("glut", [(-6.35, .5 * math.cos(2 * math.pi * k / 40), .03 + .5 * math.sin(2 * math.pi * k / 40)) for k in range(40)],
                        [tuple(range(40))], glut))
    teile.append(flamme())
    klappen = []
    for s in (1, -1):
        for seite in (1, -1):
            y = s * .78 + seite * .5
            o = quader("tor", (0, 0, 0), (SCHACHT[0] - SCHACHT[1], .5, .035), la)
            o.data.materials.append(innen)
            for p in o.data.polygons:
                p.material_index = 1 if p.normal.z > .5 else 0
            for v in o.data.vertices:
                v.co.y -= seite * .25
            o.location = ((SCHACHT[0] + SCHACHT[1]) / 2, y, -.955)
            klappen.append((o, seite))
            teile.append(o)
    unter(w, *teile)
    return w, klappen, glut


def flamme():
    """Nachbrenner: Kegel aus durchscheinendem Licht mit Stoßknoten."""
    m = bpy.data.materials.new("flamme")
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    n.clear()
    co, se = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeSeparateXYZ")
    l.new(co.outputs["Object"], se.inputs[0])

    def rechne(op, a, b=None):
        k = n.new("ShaderNodeMath")
        k.operation = op
        for i, v in enumerate((a, b)):
            if v is not None:
                if isinstance(v, (int, float)):
                    k.inputs[i].default_value = v
                else:
                    l.new(v, k.inputs[i])
        return k.outputs[0]
    laenge = rechne("DIVIDE", rechne("SUBTRACT", -7.1, se.outputs["X"]), 4.6)   # 0 an der Düse, 1 am Ende
    ab = rechne("POWER", rechne("MAXIMUM", rechne("SUBTRACT", 1, laenge), 0), 2.2)
    knoten = rechne("ADD", .55, rechne("MULTIPLY", .45, rechne("COSINE", rechne("MULTIPLY", laenge, 32))))
    lw = n.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = .35
    kern = rechne("POWER", rechne("SUBTRACT", 1, lw.outputs["Facing"]), 2.5)
    st = rechne("MULTIPLY", rechne("MULTIPLY", rechne("MULTIPLY", ab, knoten), kern), 3.2)
    ra = n.new("ShaderNodeValToRGB")
    ra.color_ramp.elements[0].color, ra.color_ramp.elements[1].color = (1, .62, .3, 1), (.55, .2, .9, 1)
    l.new(laenge, ra.inputs[0])
    em, tr, ad, au = (n.new("ShaderNode" + k) for k in ("Emission", "BsdfTransparent", "AddShader", "OutputMaterial"))
    l.new(ra.outputs[0], em.inputs[0]); l.new(st, em.inputs[1])
    l.new(em.outputs[0], ad.inputs[0]); l.new(tr.outputs[0], ad.inputs[1]); l.new(ad.outputs[0], au.inputs[0])
    o = rumpf("flamme", [(-7.05, .42, .45, .03, -.39, 2, 2), (-8.4, .40, .43, .03, -.37, 2, 2), (-10.2, .26, .29, .03, -.23, 2, 2),
                         (-11.7, .03, .06, .03, 0, 2, 2)], m, zu=(False, False))
    o.visible_shadow = False
    return o


def bombe():
    """Lenkbombe: Ogive, Leitflossen, gelber Ring. Länge 3,6 m."""
    w = bpy.data.objects.new("bombe", None)
    bpy.context.collection.objects.link(w)
    oliv = lack("oliv", (.05, .058, .032), 2.5)
    grau = lack("heck", (.085, .09, .095), 3)
    gelb = mat("gelb", (.75, .5, .03), .5)
    k = lambda x, r, e=2: (x, r, r, 0, -r, e, e)
    t = [rumpf("huelle", [k(1.8, .03), k(1.55, .12), k(1.1, .2), k(.5, .235), k(-.3, .235), k(-.8, .22)], oliv),
         rumpf("heck", [k(-.75, .225), k(-1.1, .2), k(-1.75, .15)], grau),
         rumpf("boden", [k(-1.74, .135), k(-1.765, .13)], mat("boden", (.02, .02, .02), .9), fein=1),
         rumpf("ring", [k(1.02, .213), k(.94, .222)], gelb, fein=1)]
    for i in range(4):
        a = math.pi / 4 + i * math.pi / 2
        r = lambda x, d: (x, d * math.cos(a), d * math.sin(a))
        t.append(fluegel("flosse", [r(-1.2, .14), r(-1.78, .12)], [r(-1.45, .5), r(-1.8, .5)], grau, (.05, .04)))
        t.append(fluegel("leiste", [r(.75, .2), r(-.5, .2)], [r(.5, .33), r(-.5, .33)], oliv, (.02, .02)))
    unter(w, *t)
    return w
