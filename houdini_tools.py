"""Introspection helpers. mcp_server.py sends this file's source into the live Houdini
session (bridge namespace) and then calls one of the _hai_* functions."""

import hou

_HAI_DOC_DIR = {"Object": "obj", "Driver": "out", "Cop2": "cop2", "CopNet": "copnet", "Manager": "mgr",
                "Director": "dir", "Vop": "vop", "VopNet": "vex"}


def _hai_resolve_type(type_name, category=None):
    if "/" in type_name and category is None:
        category, type_name = type_name.split("/", 1)
    cats = hou.nodeTypeCategories()
    if category:
        cat = next((c for n, c in cats.items() if n.lower() == category.lower()), None)
        if cat is None:
            raise ValueError("unknown category %r; categories: %s" % (category, sorted(cats)))
        nt = cat.nodeType(type_name)
        if nt is None:
            raise ValueError("no %s node type %r; use houdini_find_types" % (cat.name(), type_name))
        return nt
    hits = [c.nodeType(type_name) for c in cats.values() if c.nodeType(type_name)]
    if len(hits) != 1:
        raise ValueError("%r matches %d categories %s; pass category" % (
            type_name, len(hits), [h.category().name() for h in hits]))
    return hits[0]


def _hai_find_types(query, category=None, limit=40, include_hidden=False):
    words = query.lower().split()
    rows = []
    for cname, cat in hou.nodeTypeCategories().items():
        if category and cname.lower() != category.lower():
            continue
        for name, nt in cat.nodeTypes().items():
            if not include_hidden and (nt.hidden() or nt.deprecated()):
                continue
            desc = nt.description()
            hay = (name + " " + desc).lower()
            if all(w in hay for w in words):
                base = nt.nameComponents()[2].lower()
                rank = (0 if base == query.lower() else 1 if base.startswith(words[0]) else 2, len(name))
                hda = nt.definition()
                rows.append((rank, "%s/%s  \"%s\"%s" % (cname, name, desc, "  [HDA %s]" % hda.libraryFilePath() if hda else "")))
    rows.sort()
    lines = [r[1] for r in rows[:limit]]
    if len(rows) > limit:
        lines.append("... %d more; refine query or pass category" % (len(rows) - limit))
    return "\n".join(lines) or "no match"


def _hai_fmt_template(t, folder):
    ty = t.type().name()
    n = getattr(t, "numComponents", lambda: 1)()
    parts = ["[%s] " % folder if folder else "", t.name(), " (%s) " % t.label(), ty, "[%d]" % n if n > 1 else ""]
    try:
        if ty in ("Float", "Int"):
            parts.append(" default=%s range=[%s,%s]" % (tuple(t.defaultValue()), t.minValue(), t.maxValue()))
        elif ty == "String":
            parts.append(" default=%r stringType=%s" % (tuple(t.defaultValue()), t.stringType().name()))
        elif ty == "Toggle":
            parts.append(" default=%s" % t.defaultValue())
        elif ty == "Menu":
            parts.append(" default=%s" % t.defaultValue())
    except Exception:
        pass
    try:
        items = t.menuItems()
        if items:
            labels = t.menuLabels()
            menu = ", ".join("%s=%s" % (i, l) for i, l in zip(items[:25], labels[:25]))
            parts.append(" menu{%s%s}" % (menu, ", ..." if len(items) > 25 else ""))
    except Exception:
        pass
    try:
        if n > 1 and t.namingScheme() != hou.parmNamingScheme.Base1:
            parts.append(" scheme=%s" % t.namingScheme().name())
    except Exception:
        pass
    try:
        cond = {k.name(): v for k, v in t.conditionals().items()}
        if cond:
            parts.append(" cond=%s" % cond)
    except Exception:
        pass
    if t.isHidden():
        parts.append(" HIDDEN")
    return "".join(parts)


def _hai_node_type(type_name, category=None, filter=None, max_parms=400):
    nt = _hai_resolve_type(type_name, category)
    cat = nt.category().name()
    out = ["%s/%s  \"%s\"" % (cat, nt.name(), nt.description())]
    hda = nt.definition()
    out.append("source: %s" % ("HDA " + hda.libraryFilePath() if hda else "built-in"))
    try:
        out.append("inputs: %d..%d %s" % (nt.minNumInputs(), nt.maxNumInputs(), list(nt.inputLabels())))
    except Exception:
        out.append("inputs: %d..%d" % (nt.minNumInputs(), nt.maxNumInputs()))
    try:
        out.append("outputs: %d %s" % (nt.maxNumOutputs(), list(nt.outputLabels())))
    except Exception:
        pass
    if nt.deprecated():
        out.append("DEPRECATED")
    _, ns, base, ver = nt.nameComponents()
    out.append("docs: houdini_docs page=nodes/%s/%s::%s" % (
        _HAI_DOC_DIR.get(cat, cat.lower()), (ns + "::" if ns else "") + base, ver))
    if hda:
        try:
            if nt.embeddedHelp():
                out.append("embedded help: use houdini_exec hou.nodeType(%r, %r).embeddedHelp()" % (cat, nt.name()))
        except Exception:
            pass
    out.append("parms (name (label) type[components] ...); set tuples with node.parmTuple(name).set(...):")
    count = 0

    def walk(entries, folder):
        nonlocal count
        for t in entries:
            if t.type() == hou.parmTemplateType.Folder:
                walk(t.parmTemplates(), (folder + "/" if folder else "") + t.label())
                continue
            if t.type() == hou.parmTemplateType.FolderSet:
                continue
            line = _hai_fmt_template(t, folder)
            if filter and filter.lower() not in line.lower():
                continue
            count += 1
            if count <= max_parms:
                out.append("  " + line)

    walk(nt.parmTemplateGroup().entries(), "")
    if count > max_parms:
        out.append("  ... %d more parms; pass filter" % (count - max_parms))
    return "\n".join(out)


def _hai_inspect(path, cook=True, max_items=60):
    node = hou.node(path)
    if node is None:
        raise ValueError("no node at %r" % path)
    nt = node.type()
    out = ["%s  type=%s/%s" % (node.path(), nt.category().name(), nt.name())]
    if cook:
        try:
            node.cook(force=False)
        except hou.OperationFailed:
            pass
    flags = []
    for f in ("isDisplayFlagSet", "isRenderFlagSet", "isBypassed", "isTemplateFlagSet"):
        fn = getattr(node, f, None)
        if fn:
            try:
                if fn():
                    flags.append(f[2:].replace("FlagSet", "").replace("Set", "").lower())
            except Exception:
                pass
    out.append("flags: %s" % (flags or "-"))
    for kind in ("errors", "warnings", "messages"):
        msgs = getattr(node, kind)()
        if msgs:
            out.append("%s: %s" % (kind.upper(), list(msgs)))
    out.append("inputs: %s" % [(i, n.path() if n else None) for i, n in enumerate(node.inputs())])
    out.append("outputs: %s" % [n.path() for n in node.outputs()][:max_items])
    changed = []
    for p in node.parms():
        try:
            if p.isAtDefault():
                continue
            try:
                val = "expr(%s)=%r" % (p.expressionLanguage().name(), p.expression())
            except hou.OperationFailed:
                val = repr(p.eval())
            changed.append("%s=%s" % (p.name(), val[:200]))
        except Exception:
            pass
    out.append("non-default parms: %s" % (changed[:max_items] or "-"))
    kids = node.children()
    if kids:
        out.append("children (%d): %s" % (len(kids), [
            c.name() + ("!" if c.errors() else "") for c in kids][:max_items]))
    geo = None
    if isinstance(node, hou.SopNode):
        geo = node.geometry()
    elif isinstance(node, hou.ObjNode) and node.displayNode() is not None:
        geo = node.displayNode().geometry()
        out.append("display SOP: %s" % node.displayNode().path())
    if geo is not None:
        iv = geo.intrinsicValue
        out.append("geometry: points=%s prims=%s vertices=%s" % (
            iv("pointcount"), iv("primitivecount"), iv("vertexcount")))
        bb = geo.boundingBox()
        out.append("bbox min=%s max=%s" % (tuple(round(v, 4) for v in bb.minvec()), tuple(round(v, 4) for v in bb.maxvec())))
        try:
            out.append("prim types: %s" % {t.name(): geo.countPrimType(t) for t in (
                hou.primType.Polygon, hou.primType.PolySoup, hou.primType.Volume, hou.primType.VDB,
                hou.primType.PackedPrim, hou.primType.NURBSCurve, hou.primType.Mesh) if geo.countPrimType(t)})
        except Exception:
            pass
        for cls, attrs in (("detail", geo.globalAttribs()), ("point", geo.pointAttribs()),
                           ("prim", geo.primAttribs()), ("vertex", geo.vertexAttribs())):
            if attrs:
                out.append("%s attribs: %s" % (cls, ["%s:%s[%d]%s" % (a.name(), a.dataType().name(), a.size(),
                                                    "[]" if a.isArrayType() else "") for a in attrs]))
        for cls, groups in (("point", geo.pointGroups()), ("prim", geo.primGroups()), ("edge", geo.edgeGroups())):
            if groups:
                out.append("%s groups: %s" % (cls, [g.name() for g in groups][:max_items]))
    if isinstance(node, hou.LopNode):
        stage = node.stage()
        if stage is not None:
            prims = [str(p.GetPath()) for p in stage.Traverse()]
            out.append("stage prims (%d): %s" % (len(prims), prims[:max_items]))
    return "\n".join(out)
