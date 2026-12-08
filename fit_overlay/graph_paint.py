"""Draw a sampled series in data order with a bounded number of artists."""

import numpy as np
from matplotlib.collections import LineCollection, PolyCollection


def slope_values(x, y, window):
    result = np.full(len(x), np.nan)
    valid = np.isfinite(x) & np.isfinite(y)
    breaks = np.where(~valid[1:] | ~valid[:-1] | (np.diff(x) <= 0))[0] + 1
    for indices in np.split(np.arange(len(x)), breaks):
        if len(indices) < 2:
            continue
        xx, yy = x[indices], y[indices]
        if window is None:
            result[indices] = np.gradient(yy, xx)
        else:
            lo = np.maximum(xx - window / 2, xx[0])
            hi = np.minimum(xx + window / 2, xx[-1])
            result[indices] = (np.interp(hi, xx, yy) - np.interp(lo, xx, yy)) / (
                hi - lo
            )
    return result


def draw_series(ax, series, x, y, colors, drawstyle, zorder):
    style = series.fill
    line = np.asarray(series.line_color) / 255
    line_opts = dict(series.line_options)
    line_opts.update(linewidth=series.line_thickness, zorder=zorder + 1)
    if not style.get("enabled") and not style.get("apply_to_line"):
        ax.plot(x, y, color=line, drawstyle=drawstyle, **line_opts)
        return
    floor, ceiling = ax.get_ylim()
    baseline = style.get("baseline", "y_min")
    baseline = floor if baseline == "y_min" else baseline
    mode = style.get("color_mode", "fixed")
    steps = drawstyle == "steps-post"
    values = y if mode in ("sign", "value") else colors
    bounds = [baseline] if mode == "sign" else style.get("color_boundaries", [])
    palette = (
        [style["negative_color"], style["positive_color"]]
        if mode == "sign"
        else style.get("colors", [])
    )
    fixed = np.asarray(style.get("color", series.line_color)) / 255
    polygons, segments, facecolors, edgecolors = [], [], [], []
    for i in range(len(x) - 1):
        x0, x1 = x[i : i + 2]
        y0, y1 = y[i : i + 2]
        if not np.isfinite([x0, x1, y0, y1]).all():
            continue
        left, right = values[i : i + 2] if values is not None else (np.nan, np.nan)
        held = (mode == "column" and series.color_interpolation == "previous") or (
            mode in ("value", "sign") and steps
        )
        cuts = [0.0, 1.0]
        if not held and np.isfinite([left, right]).all() and left != right:
            cuts += [f for b in bounds if 0 < (f := (b - left) / (right - left)) < 1]
        if not steps and y0 != y1:
            f = (baseline - y0) / (y1 - y0)
            if 0 < f < 1:
                cuts.append(f)
        cuts = sorted(set(cuts))
        for a, b in zip(cuts, cuts[1:]):
            value = left if held else left + (right - left) * (a + b) / 2
            rgb = None
            if palette and np.isfinite(value):
                rgb = (
                    np.asarray(palette[np.searchsorted(bounds, value, side="right")])
                    / 255
                )
            color = fixed if rgb is None else rgb
            xa, xb = x0 + a * (x1 - x0), x0 + b * (x1 - x0)
            ya, yb = (y0, y0) if steps else (y0 + a * (y1 - y0), y0 + b * (y1 - y0))
            polygons.append([(xa, baseline), (xa, ya), (xb, yb), (xb, baseline)])
            facecolors.append(color)
            segments.append([(xa, ya), (xb, yb)])
            edgecolors.append(line if rgb is None and mode != "fixed" else color)
        if steps:
            vertical = [0.0, 1.0]
            if mode in {"sign", "value"} and y0 != y1:
                vertical.extend(
                    (threshold - y0) / (y1 - y0)
                    for threshold in bounds
                    if min(y0, y1) < threshold < max(y0, y1)
                )
            vertical.sort()
            for a, b in zip(vertical, vertical[1:]):
                ya, yb = y0 + a * (y1 - y0), y0 + b * (y1 - y0)
                segments.append([(x1, ya), (x1, yb)])
                value = (ya + yb) / 2 if mode in {"sign", "value"} else right
                if palette and np.isfinite(value):
                    edgecolors.append(
                        np.asarray(
                            palette[np.searchsorted(bounds, value, side="right")]
                        )
                        / 255
                    )
                else:
                    edgecolors.append(fixed if mode == "fixed" else line)
    if style.get("enabled") and polygons:
        if style.get("type") == "gradient":
            # Use one clipped ramp per palette entry; each compound path can
            # contain arbitrarily many disjoint areas with the same color.
            from matplotlib.path import Path
            from matplotlib.patches import PathPatch

            rows = max(2, int(ax.bbox.height))
            ys = np.linspace(floor, ceiling, rows)
            span = np.where(ys >= baseline, ceiling - baseline, baseline - floor)
            ratio = np.divide(
                abs(ys - baseline), span, out=np.zeros_like(ys), where=span > 0
            )
            low, high = style.get("baseline_alpha", 0.0), style.get("peak_alpha", 0.8)
            groups = {}
            for poly, color in zip(polygons, facecolors):
                groups.setdefault(tuple(color), []).append(poly)
            for color, group in groups.items():
                vertices = np.asarray(group)[:, [0, 1, 2, 3, 0], :]
                codes = np.tile([1, 2, 2, 2, 79], len(group))
                clip = PathPatch(
                    Path(vertices.reshape(-1, 2), codes), transform=ax.transData
                )
                rgba = np.ones((rows, 1, 4))
                rgba[:, :, :3] = color
                rgba[:, 0, 3] = low + (high - low) * ratio
                artist = ax.imshow(
                    rgba,
                    extent=(*ax.get_xlim(), floor, ceiling),
                    origin="lower",
                    aspect="auto",
                    interpolation="bilinear",
                    zorder=zorder,
                )
                artist.set_clip_path(clip)
        else:
            ax.add_collection(
                PolyCollection(
                    polygons,
                    facecolors=facecolors,
                    edgecolors="none",
                    antialiased=False,
                    zorder=zorder,
                    alpha=style.get("alpha", 0.3),
                )
            )
    if style.get("apply_to_line"):
        opts = dict(line_opts)
        for src, dest in (
            ("solid_capstyle", "capstyle"),
            ("solid_joinstyle", "joinstyle"),
        ):
            if src in opts:
                opts[dest] = opts.pop(src)
        ax.add_collection(LineCollection(segments, colors=edgecolors, **opts))
    else:
        ax.plot(x, y, color=line, drawstyle=drawstyle, **line_opts)


def sample_observations(values, index, method, gap_seconds, *, skip_missing=False):
    """Align numeric observations to requested timestamps, preserving gap boundaries."""
    if skip_missing:
        values = values.dropna()
    result = np.full(len(index), np.nan)
    if values.empty:
        return result
    source = values.index
    positions = source.searchsorted(index, side="right") - 1
    left = positions.clip(0, len(source) - 1)
    elapsed = (index - source[left]).total_seconds().to_numpy()
    numbers = values.to_numpy(dtype=float)
    exact = (positions >= 0) & (elapsed == 0)
    result[exact] = numbers[left[exact]]
    if method == "previous":
        valid = (positions >= 0) & (elapsed <= gap_seconds)
        result[valid] = numbers[left[valid]]
    else:
        right = (left + 1).clip(0, len(source) - 1)
        width = (source[right] - source[left]).total_seconds().to_numpy()
        valid = (positions >= 0) & ~exact & (width > 0) & (width <= gap_seconds)
        t = elapsed[valid] / width[valid]
        result[valid] = numbers[left[valid]] * (1 - t) + numbers[right[valid]] * t
    return result
