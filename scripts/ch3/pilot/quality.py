"""Offline screen-space checks on co-registered labels with explicit visibility."""
import numpy as np


def _edges(labels, valid):
    # Store vertical and horizontal adjacencies, never count a mask edge.
    return np.concatenate([
        (valid[:, 1:] & valid[:, :-1] & (labels[:, 1:] != labels[:, :-1])).ravel(),
        (valid[1:] & valid[:-1] & (labels[1:] != labels[:-1])).ravel()
    ])


def visible_quality(reference, candidate, visible, field, *, thin=None):
    """Compare two aligned screen projections. A lost candidate pixel is a miss."""
    a, b = np.ma.asarray(reference), np.ma.asarray(candidate)
    v = np.asarray(visible)
    if a.ndim != 2 or a.shape != b.shape or v.shape != a.shape or v.dtype != bool:
        raise ValueError("expected registered 2-D label maps and boolean visibility")
    if not field.categories:
        raise ValueError("explicit legal category set required")

    def valid(array):
        keep = ~np.ma.getmaskarray(array) & np.isfinite(array.data)
        if field.fill_value is not None:
            keep &= array.data != field.fill_value
        if not np.isin(array.data[keep & v], field.categories).all():
            raise ValueError("illegal visible category")
        return keep & v

    ref = valid(a)
    got = valid(b) & ref
    correct = got & (a.data == b.data)

    def recall(mask):
        n = int(mask.sum())
        return {"support": n, "recall": int((mask & correct).sum()) / n if n else None}

    result = {"visible": recall(ref), "missing": int((ref & ~got).sum()),
              "classes": {str(c): recall(ref & (a.data == c)) for c in field.categories}}
    if thin is not None:
        thin = np.asarray(thin)
        if thin.shape != ref.shape or thin.dtype != bool:
            raise ValueError("thin-layer reference must be a registered boolean mask")
        result["thin"] = recall(thin & ref)
    x, y = _edges(a.data, ref), _edges(b.data, got)
    total = int(x.sum() + y.sum())
    result["reference_edges"] = int(x.sum())
    result["candidate_edges"] = int(y.sum())
    result["exact_edge_f1"] = 2 * int((x & y).sum()) / total if total else None
    return result
