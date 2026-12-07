"""NX discovery journal (read-only spike).

Play it in NX (File > Execute > NX Open, or Tools > Journal > Play) with a part or
assembly open. It walks the assembly down to every part and writes what it can read
to CSV files with a date stamp. It changes nothing in the model and nothing in
Teamcenter, and it loads no parts: a part that is not loaded is reported as such.

Every NX call is wrapped: a call that does not exist in this NX release, or fails,
is written to the *_errors.csv file instead of stopping the journal. That file and
*_members.csv (the call names NX offers on each kind of object) are what tell us
how NX 2504 and your Teamcenter setup really behave.

Files that hold model data (values): components, attributes, materials, constraints,
pmi, expressions. Files with no model values: summary, attribute_names, members,
errors. Check any file before it leaves the building.
"""
import csv
import datetime
import os
import sys
import traceback

import NXOpen

OUT_DIR = os.path.join(os.path.expanduser("~"), "nx_discovery")   # change if needed
STAMP = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")

TABLES = {
    "components": ["level", "path", "component_name", "display_name", "parent_path", "part",
                   "loaded", "fully_loaded", "suppressed", "children"],
    "attributes": ["owner_kind", "owner", "title", "type", "category", "value", "locked",
                   "inherited", "unset", "owned_by_system", "pdm_based"],
    "materials": ["part", "body", "solid", "density", "material", "how_found", "property", "property_value"],
    "constraints": ["assembly", "constraint", "type", "suppressed", "references",
                    "component_1", "geometry_1", "component_2", "geometry_2"],
    "pmi": ["part", "source", "pmi_name", "pmi_type", "instance_type", "text"],
    "expressions": ["part", "name", "right_hand_side", "value", "units", "type"],
}
rows = {name: [] for name in TABLES}
errors = []            # where, call, error type, message
members = {}           # class name -> public member names
summary = []           # item, value


def attempt(where, call, fn, default=None):
    """Run one NX call; on failure log it and return default."""
    try:
        return fn()
    except Exception as exc:                      # noqa: BLE001 - discovery logs everything
        errors.append([where, call, type(exc).__name__, str(exc)[:300]])
        return default


def note_members(obj):
    """Remember the call names NX offers on this kind of object (once per kind)."""
    if obj is None:
        return
    name = type(obj).__module__ + "." + type(obj).__name__
    if name not in members:
        members[name] = sorted(m for m in dir(obj) if not m.startswith("_"))


def text(value):
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return " / ".join(text(v) for v in value)
    return str(value)


def enum_name(value):
    return text(getattr(value, "name", None) or value)


def label(obj):
    """A readable name for an NX object, whichever name call works."""
    for attr in ("DisplayName", "Leaf", "Name", "JournalIdentifier"):
        value = getattr(obj, attr, None) if obj is not None else None
        if value:
            return str(value)
    return type(obj).__name__ if obj is not None else ""


# ---------------------------------------------------------------- attributes
VALUE_FIELDS = (("String", "StringValue"), ("Integer", "IntegerValue"), ("Real", "RealValue"),
                ("Number", "RealValue"), ("Boolean", "BooleanValue"), ("Time", "TimeValue"))


def attr_value(obj, info, where):
    kind = enum_name(getattr(info, "Type", ""))
    for key, field in VALUE_FIELDS:
        if key.lower() in kind.lower() and hasattr(info, field):
            return text(attempt(where, "AttributeInformation." + field, lambda: getattr(info, field)))
    title = getattr(info, "Title", "")
    return text(attempt(where, "GetUserAttributeAsString",
                        lambda: obj.GetUserAttributeAsString(title, info.Type, -1)))


def collect_attributes(obj, owner_kind, owner):
    infos = attempt(owner, owner_kind + ".GetUserAttributes", lambda: list(obj.GetUserAttributes()), [])
    for info in infos:
        note_members(info)
        rows["attributes"].append([
            owner_kind, owner, text(getattr(info, "Title", "")), enum_name(getattr(info, "Type", "")),
            text(getattr(info, "Category", "")), attr_value(obj, info, owner),
            text(getattr(info, "Locked", "")), text(getattr(info, "Inherited", "")),
            text(getattr(info, "Unset", "")), text(getattr(info, "OwnedBySystem", "")),
            text(getattr(info, "PdmBased", "")),
        ])


# ---------------------------------------------------------------- one part
def collect_materials(part, name):
    bodies = attempt(name, "Part.Bodies", lambda: list(part.Bodies), [])
    for body in bodies:
        note_members(body)
        body_name = label(body)
        solid = attempt(name, "Body.IsSolidBody", lambda: body.IsSolidBody)
        density = attempt(name, "Body.Density", lambda: body.Density)
        mat = attempt(name, "Body.GetPhysicalMaterial", lambda: body.GetPhysicalMaterial())
        note_members(mat)
        mat_name = label(mat) if mat is not None else ""
        props = []
        if mat is not None:
            props = attempt(name, "PhysicalMaterial.GetPropTable/property names",
                            lambda: material_properties(part, mat), [])
        base = [name, body_name, text(solid), text(density), mat_name,
                "Body.GetPhysicalMaterial" if mat is not None else "not found"]
        if props:
            for prop, value in props:
                rows["materials"].append(base + [prop, value])
        else:
            rows["materials"].append(base + ["", ""])
    # Materials known to the part, whether or not a body points at them.
    coll = attempt(name, "Part.MaterialManager.PhysicalMaterials",
                   lambda: part.MaterialManager.PhysicalMaterials)
    note_members(coll)
    for mat in attempt(name, "iterate PhysicalMaterials", lambda: list(coll), []) if coll is not None else []:
        note_members(mat)
        rows["materials"].append([name, "", "", "", label(mat), "Part.MaterialManager.PhysicalMaterials", "", ""])


def material_properties(part, mat):
    coll = part.MaterialManager.PhysicalMaterials
    names = list(coll.GetMaterialPropertyNeutralNames(mat.Name))
    out = []
    for prop in names:
        out.append((prop, text(attempt(mat.Name, "GetMaterialPropertyValue",
                                       lambda: coll.GetMaterialPropertyValue(mat.Name, prop)))))
    return out


def collect_pmi(part, name):
    mgr = attempt(name, "Part.PmiManager", lambda: part.PmiManager)
    note_members(mgr)
    pmis = attempt(name, "PmiManager.Pmis", lambda: list(mgr.Pmis), []) if mgr is not None else []
    for pmi in pmis:
        note_members(pmi)
        pmi_name = label(pmi)
        instances = attempt(name, "Pmi.GetDisplayInstances", lambda: list(pmi.GetDisplayInstances()), [])
        for inst in instances or [None]:
            note_members(inst)
            words = ""
            if inst is not None and hasattr(inst, "GetText"):
                words = text(attempt(name, type(inst).__name__ + ".GetText", lambda: inst.GetText()))
            rows["pmi"].append([name, "PMI", pmi_name, type(pmi).__name__,
                                type(inst).__name__ if inst is not None else "", words])
        collect_attributes(pmi, "pmi", name + " / " + pmi_name)
    notes = attempt(name, "Part.Notes", lambda: list(part.Notes), [])
    for note in notes:
        note_members(note)
        words = text(attempt(name, "Note.GetText", lambda: note.GetText()))
        rows["pmi"].append([name, "note", label(note), type(note).__name__, "", words])


def collect_expressions(part, name):
    for expr in attempt(name, "Part.Expressions", lambda: list(part.Expressions), []):
        note_members(expr)
        units = attempt(name, "Expression.Units", lambda: expr.Units)
        rows["expressions"].append([
            name, text(getattr(expr, "Name", "")),
            text(attempt(name, "Expression.RightHandSide", lambda: expr.RightHandSide)),
            text(attempt(name, "Expression.Value", lambda: expr.Value)),
            label(units) if units is not None else "",
            text(attempt(name, "Expression.Type", lambda: expr.Type)),
        ])


def collect_constraints(part, name):
    pos = attempt(name, "ComponentAssembly.Positioner", lambda: part.ComponentAssembly.Positioner)
    note_members(pos)
    cons = attempt(name, "Positioner.Constraints", lambda: list(pos.Constraints), []) if pos is not None else []
    for con in cons:
        note_members(con)
        refs = attempt(name, "Constraint.GetReferences", lambda: list(con.GetReferences()), [])
        ends = []
        for ref in refs[:2]:
            note_members(ref)
            movable = attempt(name, "ConstraintReference.GetMovableObject", lambda: ref.GetMovableObject())
            geom = attempt(name, "ConstraintReference.GetGeometry", lambda: ref.GetGeometry())
            ends += [label(movable), type(geom).__name__ if geom is not None else ""]
        ends += [""] * (4 - len(ends))
        rows["constraints"].append([
            name, label(con), enum_name(attempt(name, "Constraint.ConstraintType", lambda: con.ConstraintType)),
            text(attempt(name, "Constraint.Suppressed", lambda: con.Suppressed)), len(refs)] + ends)


def collect_part(part, has_children):
    note_members(part)
    name = label(part)
    collect_attributes(part, "part", name)
    collect_materials(part, name)
    collect_pmi(part, name)
    collect_expressions(part, name)
    if has_children:
        collect_constraints(part, name)


# ---------------------------------------------------------------- assembly walk
def walk(comp, parent_path, level, seen):
    note_members(comp)
    shown = label(comp)
    path = parent_path + "/" + shown if parent_path else shown
    proto = attempt(path, "Component.Prototype", lambda: comp.Prototype)
    children = attempt(path, "Component.GetChildren", lambda: list(comp.GetChildren()), [])
    fully = attempt(path, "Part.IsFullyLoaded", lambda: proto.IsFullyLoaded) if proto is not None else False
    rows["components"].append([
        level, path, text(getattr(comp, "Name", "")), text(getattr(comp, "DisplayName", "")), parent_path,
        label(proto) if proto is not None else "", proto is not None, text(fully),
        text(attempt(path, "Component.IsSuppressed", lambda: comp.IsSuppressed)), len(children)])
    if level > 0:
        collect_attributes(comp, "component", path)
    if proto is not None:
        key = attempt(path, "Part.Tag", lambda: proto.Tag, id(proto))
        if key not in seen:
            seen.add(key)
            collect_part(proto, bool(children))
    for child in children:
        walk(child, path, level + 1, seen)


def teamcenter_check(session):
    try:
        import NXOpen.UF
        uf = NXOpen.UF.UFSession.GetUFSession()
        note_members(uf)
        summary.append(["teamcenter_active (UF.IsUgmanagerActive)",
                        text(attempt("session", "UF.IsUgmanagerActive", lambda: uf.UF.IsUgmanagerActive()))])
    except Exception as exc:                      # noqa: BLE001
        errors.append(["session", "import NXOpen.UF", type(exc).__name__, str(exc)[:300]])
    for attr in ("PdmSession", "PdmManager"):
        obj = attempt("session", "Session." + attr, lambda: getattr(session, attr))
        note_members(obj)
        summary.append(["Session." + attr + " available", obj is not None])


# ---------------------------------------------------------------- output
def write_csv(kind, header, data):
    path = os.path.join(OUT_DIR, "nx_discovery_" + STAMP + "_" + kind + ".csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        out = csv.writer(handle)
        out.writerow(header)
        out.writerows(data)
    return path


def attribute_names():
    counts = {}
    for owner_kind, _, title, kind, category, value, *_ in rows["attributes"]:
        key = (owner_kind, title, kind, category)
        seen, empty = counts.get(key, (0, 0))
        counts[key] = (seen + 1, empty + (0 if value else 1))
    return [list(k) + [n, e] for k, (n, e) in sorted(counts.items())]


def write_all():
    os.makedirs(OUT_DIR, exist_ok=True)
    written = [write_csv(kind, TABLES[kind], rows[kind]) for kind in TABLES]
    written.append(write_csv("attribute_names", ["owner_kind", "title", "type", "category", "count", "empty"],
                             attribute_names()))
    written.append(write_csv("members", ["class", "member"],
                             [[cls, m] for cls in sorted(members) for m in members[cls]]))
    written.append(write_csv("errors", ["where", "call", "error", "message"], errors))
    counts = [["rows_" + kind, len(rows[kind])] for kind in TABLES] + [["errors", len(errors)]]
    written.append(write_csv("summary", ["item", "value"], summary + counts))
    return written


def main():
    session = NXOpen.Session.GetSession()
    lw = session.ListingWindow
    lw.Open()
    summary.append(["python", sys.version.split()[0]])
    summary.append(["UGII_VERSION", text(attempt("session", "GetEnvironmentVariableValue",
                                                 lambda: session.GetEnvironmentVariableValue("UGII_VERSION")))])
    summary.append(["run_at", STAMP])
    try:
        display = session.Parts.Display
        if display is None:
            lw.WriteLine("Open a part or assembly first.")
            return
        note_members(session)
        teamcenter_check(session)
        root = attempt("display part", "ComponentAssembly.RootComponent",
                       lambda: display.ComponentAssembly.RootComponent)
        summary.append(["is_assembly", root is not None])
        if root is not None:
            walk(root, "", 0, set())
        else:
            collect_part(display, False)
    except Exception:                             # noqa: BLE001 - keep whatever was gathered
        errors.append(["journal", "main", "crash", traceback.format_exc()[-1500:]])
    written = write_all()
    lw.WriteLine("Discovery finished. %d calls failed (see the errors file)." % len(errors))
    for path in written:
        lw.WriteLine(path)


if __name__ == "__main__":
    main()
