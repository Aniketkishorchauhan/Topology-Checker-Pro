# -*- coding: utf-8 -*-
"""
topology_engine.py
Core topology checking logic — Qt5/Qt6 compatible.
Uses QWKB from compat.py for geometry-type enum portability.
"""

from qgis.core import (
    QgsGeometry, QgsRectangle, QgsSpatialIndex,
    QgsWkbTypes, QgsPointXY,
)
from qgis.PyQt.QtCore import QObject, pyqtSignal

from ..compat import QWKB


class TopologyError:
    DUPLICATE_GEOMETRY = "Duplicate Geometry"
    SELF_INTERSECTION  = "Self Intersection"
    INVALID_GEOMETRY   = "Invalid Geometry"
    OVERLAP            = "Overlap"
    GAP                = "Gap (Unclosed Ring)"
    DANGLE             = "Dangle (Loose End)"
    MULTIPART          = "Multipart Geometry"
    NULL_GEOMETRY      = "Null Geometry"

    def __init__(self, error_type, fid, layer_name, geometry, description=""):
        self.error_type  = error_type
        self.fid         = fid
        self.layer_name  = layer_name
        self.geometry    = geometry   # precise error geometry, NOT the whole feature
        self.description = description

    @property
    def bbox(self):
        """
        Returns a zoom extent centred on the error geometry.
        - For point/line errors: fixed buffer so the view is tight around the issue.
        - For polygon errors (overlaps): use the actual polygon extent + small margin.
        """
        if self.geometry is None or self.geometry.isNull():
            return None

        bb = self.geometry.boundingBox()

        # Polygon error (e.g. overlap area) — zoom to the overlap shape + 20% margin
        if self.geometry.type() == QWKB.PolygonGeometry:
            bb.scale(1.2)
            return bb

        # Point / line error — build a fixed buffer around the centre
        cx, cy = bb.center().x(), bb.center().y()
        # Use the larger of: actual extent, or a minimum visible window.
        # 500 units works for projected CRS (metres); for geographic CRS
        # (degrees) the layer extent is used to auto-scale below.
        half = max(bb.width(), bb.height()) * 0.5
        min_half = 500.0          # metres in projected CRS; ~0.005° in geographic
        half = max(half, min_half)
        # Keep the window reasonably tight — cap at 5 km
        half = min(half, 5000.0)
        return QgsRectangle(cx - half, cy - half, cx + half, cy + half)


def _precise_invalidity_point(geom):
    """
    Ask GEOS where exactly a geometry is invalid and return that point.
    Falls back to centroid if GEOS does not provide a location.
    """
    try:
        # QgsGeometry.validateGeometry returns a list of QgsGeometry.Error objects
        errors = geom.validateGeometry()
        if errors:
            pt = errors[0].where()   # QgsPointXY of the problem location
            return QgsGeometry.fromPointXY(pt)
    except Exception:
        pass
    return geom.centroid()


def _self_intersection_point(geom):
    """
    Find the self-intersection point of a geometry.
    Uses the difference between the geometry and its convex hull boundary
    as a proxy, but prefers GEOS validateGeometry location.
    """
    return _precise_invalidity_point(geom)


def _smallest_part_centroid(geom):
    """
    For multipart geometries return the centroid of the smallest part —
    that is often the problematic sliver or orphan fragment.
    """
    try:
        raw = geom.constGet()
        n   = raw.numGeometries()
        if n == 0:
            return geom.centroid()
        smallest = None
        smallest_area = float("inf")
        for k in range(n):
            part = raw.geometryN(k)
            # Use bounding-box area as a fast proxy for part size
            bb   = QgsGeometry(part.clone()).boundingBox()
            area = bb.width() * bb.height()
            if area < smallest_area:
                smallest_area = area
                smallest = part
        if smallest:
            return QgsGeometry(smallest.clone()).centroid()
    except Exception:
        pass
    return geom.centroid()


class TopologyEngine(QObject):

    progress    = pyqtSignal(int, str)
    error_found = pyqtSignal(object)

    CHECKS_POLYGON = [
        TopologyError.INVALID_GEOMETRY, TopologyError.NULL_GEOMETRY,
        TopologyError.DUPLICATE_GEOMETRY, TopologyError.SELF_INTERSECTION,
        TopologyError.OVERLAP, TopologyError.GAP, TopologyError.MULTIPART,
    ]
    CHECKS_LINE = [
        TopologyError.INVALID_GEOMETRY, TopologyError.NULL_GEOMETRY,
        TopologyError.DUPLICATE_GEOMETRY, TopologyError.SELF_INTERSECTION,
        TopologyError.DANGLE, TopologyError.MULTIPART,
    ]
    CHECKS_POINT = [
        TopologyError.INVALID_GEOMETRY, TopologyError.NULL_GEOMETRY,
        TopologyError.DUPLICATE_GEOMETRY,
    ]

    def __init__(self, parent=None):
        super(TopologyEngine, self).__init__(parent)
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run_checks(self, layer, enabled_checks):
        self._cancelled = False
        errors = []
        if layer is None or not layer.isValid():
            return errors

        features  = list(layer.getFeatures())
        total     = len(features)
        if total == 0:
            return errors

        layer_name = layer.name()
        geom_type  = QgsWkbTypes.geometryType(layer.wkbType())

        use_spatial = any(c in enabled_checks for c in [
            TopologyError.DUPLICATE_GEOMETRY,
            TopologyError.OVERLAP,
            TopologyError.DANGLE,
        ])
        spatial_index = QgsSpatialIndex() if use_spatial else None
        feat_map = {}

        # ── Pass 1: single-feature checks ────────────────────────────────
        for i, feat in enumerate(features):
            if self._cancelled:
                break

            self.progress.emit(int(i / total * 60),
                               "Checking feature {}/{}...".format(i + 1, total))
            fid  = feat.id()
            geom = feat.geometry()

            if TopologyError.NULL_GEOMETRY in enabled_checks:
                if geom is None or geom.isNull() or geom.isEmpty():
                    err = TopologyError(TopologyError.NULL_GEOMETRY, fid,
                                        layer_name, QgsGeometry(),
                                        "Feature has no geometry")
                    errors.append(err); self.error_found.emit(err)
                    if use_spatial:
                        feat_map[fid] = feat
                    continue

            if TopologyError.INVALID_GEOMETRY in enabled_checks:
                if not geom.isGeosValid():
                    # Zoom to the exact GEOS-reported invalidity location
                    precise_pt = _precise_invalidity_point(geom)
                    err = TopologyError(TopologyError.INVALID_GEOMETRY, fid,
                                        layer_name, precise_pt,
                                        "Geometry fails GEOS validity test")
                    errors.append(err); self.error_found.emit(err)

            if TopologyError.SELF_INTERSECTION in enabled_checks:
                if not geom.isSimple():
                    # Zoom to the self-intersection point
                    precise_pt = _self_intersection_point(geom)
                    err = TopologyError(TopologyError.SELF_INTERSECTION, fid,
                                        layer_name, precise_pt,
                                        "Geometry self-intersects")
                    errors.append(err); self.error_found.emit(err)

            if TopologyError.MULTIPART in enabled_checks:
                if geom.isMultipart():
                    parts = geom.constGet().numGeometries()
                    # Only flag as an error if there are genuinely 2+ parts.
                    # A MultiPolygon with 1 part is just a storage type issue —
                    # not a topology problem worth flagging.
                    if parts >= 2:
                        precise_pt = _smallest_part_centroid(geom)
                        err = TopologyError(TopologyError.MULTIPART, fid,
                                            layer_name, precise_pt,
                                            "Multipart geometry ({} parts)".format(parts))
                        errors.append(err); self.error_found.emit(err)

            if (TopologyError.GAP in enabled_checks
                    and geom_type == QWKB.PolygonGeometry):
                raw = geom.constGet()
                if raw:
                    if raw.geometryType() == "MultiPolygon":
                        polys = [raw.geometryN(k) for k in range(raw.numGeometries())]
                    else:
                        polys = [raw]
                    found_gap = False
                    for poly in polys:
                        if found_gap:
                            break
                        rings = ([poly.exteriorRing()] +
                                 [poly.interiorRing(k) for k in range(poly.numInteriorRings())])
                        for ring in rings:
                            if ring and ring.numPoints() > 0:
                                s, e = ring.startPoint(), ring.endPoint()
                                if s.x() != e.x() or s.y() != e.y():
                                    # Store the exact unclosed point
                                    err = TopologyError(
                                        TopologyError.GAP, fid, layer_name,
                                        QgsGeometry.fromPointXY(QgsPointXY(s.x(), s.y())),
                                        "Ring is not closed at ({:.4f}, {:.4f})".format(
                                            s.x(), s.y()))
                                    errors.append(err); self.error_found.emit(err)
                                    found_gap = True
                                    break

            if use_spatial:
                feat_map[fid] = feat
                spatial_index.addFeature(feat)

        # ── Pass 2: multi-feature checks ─────────────────────────────────
        if use_spatial and not self._cancelled:
            processed = set()
            for i, feat in enumerate(features):
                if self._cancelled:
                    break
                self.progress.emit(60 + int(i / total * 35),
                                   "Cross-checking feature {}/{}...".format(i + 1, total))
                fid  = feat.id()
                geom = feat.geometry()
                if geom is None or geom.isNull() or geom.isEmpty():
                    continue

                for cid in spatial_index.intersects(geom.boundingBox()):
                    if cid == fid:
                        continue
                    pair = (min(fid, cid), max(fid, cid))
                    if pair in processed:
                        continue
                    processed.add(pair)

                    other_geom = feat_map[cid].geometry() if cid in feat_map else None
                    if other_geom is None or other_geom.isNull():
                        continue

                    if TopologyError.DUPLICATE_GEOMETRY in enabled_checks:
                        if geom.equals(other_geom):
                            err = TopologyError(
                                TopologyError.DUPLICATE_GEOMETRY, fid, layer_name,
                                geom.centroid(),
                                "Duplicate of feature {}".format(cid))
                            errors.append(err); self.error_found.emit(err)

                    if (TopologyError.OVERLAP in enabled_checks
                            and geom_type == QWKB.PolygonGeometry):
                        if geom.intersects(other_geom):
                            ix = geom.intersection(other_geom)
                            if ix and not ix.isNull() and ix.area() > 1e-10:
                                # Store the actual overlap polygon — zoom will fit to it
                                err = TopologyError(
                                    TopologyError.OVERLAP, fid, layer_name, ix,
                                    "Overlaps feature {} (area={:.6f})".format(cid, ix.area()))
                                errors.append(err); self.error_found.emit(err)

        # ── Dangle check: per-feature, all neighbors checked before flagging ──
        if (TopologyError.DANGLE in enabled_checks
                and geom_type == QWKB.LineGeometry
                and spatial_index is not None
                and not self._cancelled):
            for feat in features:
                if self._cancelled:
                    break
                fid  = feat.id()
                geom = feat.geometry()
                if geom is None or geom.isNull() or geom.isEmpty():
                    continue
                vertices = list(geom.vertices())
                if not vertices:
                    continue
                for ep in [vertices[0], vertices[-1]]:
                    pt  = QgsGeometry.fromPointXY(QgsPointXY(ep.x(), ep.y()))
                    buf = pt.buffer(1e-8, 5)
                    neighbors = spatial_index.intersects(buf.boundingBox())
                    connected = any(
                        feat_map[cid].geometry().intersects(buf)
                        for cid in neighbors
                        if cid != fid and cid in feat_map
                    )
                    if not connected:
                        # pt is the exact dangling endpoint
                        err = TopologyError(
                            TopologyError.DANGLE, fid, layer_name, pt,
                            "Dangling endpoint at ({:.4f}, {:.4f})".format(
                                ep.x(), ep.y()))
                        errors.append(err); self.error_found.emit(err)

        self.progress.emit(100, "Done - {} error(s) found.".format(len(errors)))
        return errors
