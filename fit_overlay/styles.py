"""Resolve JSON themes before building typed overlay configurations."""

from copy import deepcopy
import json
import re
import warnings


NAMESPACES = {"graph", "map", "metric", "poi", "text_overlay", "time"}
COMMON = {"background", "text"}
GRAPH_FIELDS = {
    "line": {"color": "line_color", "width": "line_thickness"},
    "plot": {"background_color": "plot_background_color"},
    "current_marker": {
        "color": "current_marker_color",
        "radius": "current_marker_radius",
        "thickness": "current_marker_thickness",
    },
}


def merge(base, changes):
    """Keep explicit nulls through all layers so earlier values cannot reappear."""
    result = deepcopy(base)
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def mapping(value, location):
    if not isinstance(value, dict):
        raise ValueError(f"{location} must be a JSON object")
    return value


def resource_paths(value, directory, key=None):
    if isinstance(value, dict):
        if key == "directional_icons":
            return {k: resource_paths(v, directory, "icon") for k, v in value.items()}
        return {k: resource_paths(v, directory, k) for k, v in value.items()}
    if isinstance(value, str) and key in {"background", "icon", "path", "font_path"}:
        return str((directory / value).resolve())
    return value


def named(definitions, name):
    if name is None:
        return {}
    if not isinstance(name, str) or name not in definitions:
        raise ValueError(f"Unknown named style: {name!r}")
    return definitions[name]


GRAPH_RC = {
    "axes": {"color": ["axes.edgecolor"], "width": ["axes.linewidth"]},
    "grid": {
        "color": ["grid.color"],
        "style": ["grid.linestyle"],
        "alpha": ["grid.alpha"],
        "width": ["grid.linewidth"],
        "enabled": ["axes.grid"],
    },
    "ticks": {
        "color": ["xtick.color", "ytick.color"],
        "font_size": ["xtick.labelsize", "ytick.labelsize"],
        "x_major_size": ["xtick.major.size"],
        "y_major_size": ["ytick.major.size"],
    },
    "font": {"family": ["font.family"], "size": ["font.size"], "color": ["text.color"]},
}


def flatten_graph(style):
    result = {}
    if "rc_params" in style:
        result["rc_params"] = deepcopy(style["rc_params"] or {})
    for key, value in style.items():
        if key == "rc_params":
            continue
        if key in GRAPH_RC:
            for prop, setting in mapping(value, key).items():
                if prop not in GRAPH_RC[key]:
                    raise ValueError(f"Unknown graph style property: {key}.{prop}")
                if prop == "color" and isinstance(setting, list):
                    setting = tuple(channel / 255 for channel in setting)
                for rc_key in GRAPH_RC[key][prop]:
                    result.setdefault("rc_params", {})[rc_key] = setting
            continue
        if key not in GRAPH_FIELDS:
            result[key] = value
            continue
        for prop, setting in mapping(value, key).items():
            if key == "line" and prop in {"style", "alpha", "capstyle", "joinstyle"}:
                option = {
                    "style": "linestyle",
                    "capstyle": "solid_capstyle",
                    "joinstyle": "solid_joinstyle",
                }.get(prop, prop)
                result.setdefault("line_options", {})[option] = setting
                continue
            if prop not in GRAPH_FIELDS[key]:
                raise ValueError(f"Unknown graph style property: {key}.{prop}")
            result[GRAPH_FIELDS[key][prop]] = setting
    return result


GRAPH_LEGACY = {
    "line_color": ("line", "color"),
    "line_thickness": ("line", "width"),
    "plot_background_color": ("plot", "background_color"),
    "current_marker_color": ("current_marker", "color"),
    "current_marker_radius": ("current_marker", "radius"),
    "current_marker_thickness": ("current_marker", "thickness"),
    "text_color": ("value_text", "color"),
    "value_font_scale": ("value_text", "font_scale"),
    "value_font_size": ("value_text", "font_size"),
    "value_font_path": ("value_text", "font_path"),
    "value_position": ("value_text", "position"),
    "value_thickness": ("value_text", "thickness"),
}
STYLE_KEYS = {
    "graph": {
        "axes",
        "grid",
        "ticks",
        "font",
        "line",
        "fill",
        "current_marker",
        "rc_params",
        "plot",
        "background",
        "padding",
        "grid_color",
        "axis_color",
        "matplotlib_dpi",
        "show_axes",
        "axes_layer_order",
        "show_x_axis_labels",
        "x_axis_nbins",
        "show_current_marker",
        "show_value",
        "value_text",
        "poi_text",
        "poi_icon_size",
        "poi_position",
    },
    "poi": {"emoji", "icon", "icon_size"},
    "metric": {"background", "text", "positive_color", "negative_color"},
    "text_overlay": {"background", "text"},
    "time": {"background", "text"},
    "map": {
        "background",
        "route_color",
        "track_color",
        "route_thickness",
        "track_thickness",
        "icon",
        "directional_icons",
        "icon_size",
        "use_icon",
        "circle_radius",
        "poi_icon_size",
        "poi_text",
    },
}


def clear_unset(value):
    """Materialize a resolved style only after all inheritance has completed."""
    if isinstance(value, dict):
        return {k: clear_unset(v) for k, v in value.items() if v is not None}
    return value


def normalize_legacy(item, overrides, graph):
    legacy = dict(GRAPH_LEGACY) if graph else {}
    legacy.update(
        background_color=("background", "color"),
        background_alpha=("background", "alpha"),
    )
    normalized = {}
    for key, (group, prop) in legacy.items():
        if key not in item:
            continue
        value = item.pop(key)
        message = f"{key} is deprecated; use {group}.{prop}"
        if prop in (overrides.get(group) or {}):
            message += "; style_overrides takes precedence"
        warnings.warn(message, FutureWarning, stacklevel=4)
        normalized.setdefault(group, {})[prop] = value
    return normalized


def check_keys(style, allowed, location):
    unknown = style.keys() - allowed
    if unknown:
        raise ValueError(f"{location}: unsupported style properties {sorted(unknown)}")


def resolve_item(raw, definitions, namespace):
    item = dict(raw)
    allowed = STYLE_KEYS[namespace]
    overrides = mapping(item.pop("style_overrides", {}), "style_overrides")
    check_keys(overrides, allowed, f"{namespace}.style_overrides")
    selected = named(definitions, item.pop("style", None))
    style = merge(definitions.get("default", {}), selected)
    explicit = normalize_legacy(item, overrides, namespace == "graph")
    if isinstance(item.get("background"), str):
        item["background"] = {"type": "image", "path": item["background"]}
    for key in allowed & item.keys():
        explicit[key] = (
            merge(explicit.get(key, {}), item[key])
            if isinstance(item[key], dict)
            else item[key]
        )
        del item[key]
    style = merge(merge(style, explicit), overrides)
    materialized = clear_unset(style)
    if namespace == "graph":
        materialized = flatten_graph(materialized)
        rc = materialized.get("rc_params", {})
        if "line_color" not in materialized and "lines.color" in rc:
            from matplotlib.colors import to_rgb

            materialized["line_color"] = [
                round(c * 255) for c in to_rgb(rc["lines.color"])
            ]
        if "line_thickness" not in materialized and "lines.linewidth" in rc:
            materialized["line_thickness"] = float(rc["lines.linewidth"])
    return {**item, **materialized}


def resolve_config_styles(raw, directory):
    path = raw.get("style_path")
    external = {}
    if path is not None:
        path = (directory / path).resolve()
        with path.open(encoding="utf-8") as stream:
            external = resource_paths(
                mapping(json.load(stream), str(path)), path.parent
            )
    local = resource_paths(mapping(raw.get("styles", {}), "styles"), directory)
    definitions = merge(external, local)
    unknown = definitions.keys() - NAMESPACES - COMMON
    if unknown:
        raise ValueError(f"stylesに未対応の設定があります: {sorted(unknown)}")
    for common in {"text"} & definitions.keys():
        if definitions[common] is not None:
            mapping(definitions[common], f"styles.{common}")
    for ns in NAMESPACES & definitions.keys():
        for name, style in mapping(definitions[ns], ns).items():
            check_keys(mapping(style, f"{ns}.{name}"), STYLE_KEYS[ns], f"{ns}.{name}")
    result = dict(raw)
    result["styles"] = {}
    overlays = raw.get("overlays", [])
    if not isinstance(overlays, list):
        raise ValueError("overlaysは配列で指定してください。")
    result["overlays"] = []
    for overlay in overlays:
        item = mapping(overlay, "overlay")
        kind = item.get("type")
        ns = "text_overlay" if kind == "text" else kind
        if kind == "graph" and item.get("style_path"):
            if path:
                raise ValueError(
                    "Remove graph style_path and migrate its .mplstyle into the JSON theme"
                )
            warnings.warn(
                "Graph style_path (.mplstyle) is deprecated; use a JSON theme",
                FutureWarning,
                stacklevel=2,
            )
        if ns not in STYLE_KEYS:
            result["overlays"].append(item)
            continue
        definitions_for_kind = dict(definitions.get(ns, {}))
        shared = {}
        if "background" in definitions:
            shared["background"] = definitions["background"]
        if "text" in definitions:
            if kind == "graph":
                shared["value_text"] = definitions["text"]
            elif kind in {"metric", "time", "text"}:
                shared["text"] = definitions["text"]
        definitions_for_kind["default"] = merge(
            shared, definitions_for_kind.get("default", {})
        )
        resolved = resolve_item(item, definitions_for_kind, ns)
        if kind == "graph" and isinstance(item.get("series"), list):
            series = []
            for entry in item["series"]:
                entry = dict(mapping(entry, "series"))
                chosen = named(definitions_for_kind, entry.pop("style", None))
                override = mapping(
                    entry.pop("style_overrides", {}), "series.style_overrides"
                )
                if override.keys() - {"line", "fill"}:
                    raise ValueError(
                        "series.style_overrides only accepts line and fill"
                    )
                series_style = {
                    k: v for k, v in chosen.items() if k in {"line", "fill"}
                }
                # Reconstruct the resolved graph line for individual property overrides.
                inherited = {"fill": resolved.get("fill", {}), "line": {}}
                for prop, key in GRAPH_FIELDS["line"].items():
                    if key in resolved:
                        inherited["line"][prop] = resolved[key]
                for prop, key in {
                    "style": "linestyle",
                    "alpha": "alpha",
                    "capstyle": "solid_capstyle",
                    "joinstyle": "solid_joinstyle",
                }.items():
                    if key in resolved.get("line_options", {}):
                        inherited["line"][prop] = resolved["line_options"][key]
                style = merge(inherited, series_style)
                for old, prop in (("line_color", "color"), ("line_thickness", "width")):
                    if old in item:
                        style["line"][prop] = resolved[old]
                explicit = normalize_legacy(entry, override, True)
                style = flatten_graph(
                    clear_unset(merge(merge(style, explicit), override))
                )
                # Supply the built-in defaults when a series explicitly cleared an
                # inherited field. The downstream parser also serves legacy callers.
                for key, default in (
                    ("line_color", [80, 220, 255]),
                    ("line_thickness", 3),
                    ("fill", {}),
                    ("line_options", {}),
                ):
                    style.setdefault(key, default)
                series.append({**entry, **style})
            resolved["series"] = series
        result["overlays"].append(resolved)
    points = raw.get("points_of_interest")
    if isinstance(points, dict):
        poi = dict(points)
        poi_styles = definitions.get("poi", {})
        sources = poi.get("sources", [])
        if isinstance(sources, list):
            poi["sources"] = [
                resolve_item(mapping(v, "sources"), poi_styles, "poi") for v in sources
            ]
        items = poi.get("items", [])
        if isinstance(items, list):
            resolved_items = []
            for item in items:
                item = mapping(item, "items")
                definitions_for_item = poi_styles
                # Generated GPX waypoint IDs are stable within a source.
                match = re.fullmatch(
                    r"gpx_wpt_([1-9][0-9]*)_[1-9][0-9]*", str(item.get("id", ""))
                )
                if match and 0 < int(match[1]) <= len(poi.get("sources", [])):
                    source = poi["sources"][int(match[1]) - 1]
                    inherited = {
                        key: source[key] for key in STYLE_KEYS["poi"] if key in source
                    }
                    definitions_for_item = {**poi_styles, "default": inherited}
                resolved_items.append(resolve_item(item, definitions_for_item, "poi"))
            poi["items"] = resolved_items
        result["points_of_interest"] = poi
    return result
