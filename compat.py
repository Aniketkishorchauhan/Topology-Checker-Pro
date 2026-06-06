# -*- coding: utf-8 -*-
"""
compat.py
Resolves Qt5 vs Qt6 enum differences once at import time.

Usage:
    from .compat import QT, QWKB, QDOCK
    widget.setAllowedAreas(QT.LeftDockWidgetArea | QT.RightDockWidgetArea)
    dock.setFeatures(QDOCK.Movable | QDOCK.Floatable | QDOCK.Closable)
    rb = QgsRubberBand(canvas, QWKB.LineGeometry)
"""

from qgis.PyQt import QtCore
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QHeaderView, QSizePolicy, QFrame, QDockWidget
)
from qgis.core import QgsWkbTypes

QT_VERSION = int(QtCore.QT_VERSION_STR.split(".")[0])   # 5 or 6


def _e(obj, *paths):
    """
    Walk dotted attribute paths on obj, return first that resolves.
    Tries Qt6 path first, then Qt5 fallback.
    """
    for path in paths:
        cur = obj
        try:
            for part in path.split("."):
                cur = getattr(cur, part)
            return cur
        except AttributeError:
            continue
    raise AttributeError("None of {} found on {}".format(paths, obj))


class _QT:
    """Normalised Qt enums — identical names regardless of Qt version."""

    # Dock areas (on Qt namespace)
    LeftDockWidgetArea  = _e(Qt, "LeftDockWidgetArea",
                               "DockWidgetArea.LeftDockWidgetArea")
    RightDockWidgetArea = _e(Qt, "RightDockWidgetArea",
                               "DockWidgetArea.RightDockWidgetArea")

    # Item / model roles
    UserRole = _e(Qt, "UserRole", "ItemDataRole.UserRole")

    # Context menu policy
    CustomContextMenu = _e(Qt, "CustomContextMenu",
                            "ContextMenuPolicy.CustomContextMenu")

    # Case sensitivity
    CaseInsensitive = _e(Qt, "CaseInsensitive",
                          "CaseSensitivity.CaseInsensitive")

    # Frame shape (on QFrame)
    HLine = _e(QFrame, "HLine", "Shape.HLine")

    # Table / view
    SelectRows       = _e(QAbstractItemView, "SelectRows",
                           "SelectionBehavior.SelectRows")
    NoEditTriggers   = _e(QAbstractItemView, "NoEditTriggers",
                           "EditTrigger.NoEditTriggers")
    ResizeToContents = _e(QHeaderView, "ResizeToContents",
                           "ResizeMode.ResizeToContents")
    Stretch          = _e(QHeaderView, "Stretch",
                           "ResizeMode.Stretch")
    ExpandingPolicy  = _e(QSizePolicy, "Expanding", "Policy.Expanding")
    FixedPolicy      = _e(QSizePolicy, "Fixed",     "Policy.Fixed")

    # Links
    LinksAccessibleByMouse = _e(Qt, "LinksAccessibleByMouse",
                                  "TextInteractionFlag.LinksAccessibleByMouse")


class _QDOCK:
    """
    QDockWidget feature flags.
    Qt5: QDockWidget.DockWidgetMovable  (flat)
    Qt6: QDockWidget.DockWidgetFeature.DockWidgetMovable  (scoped)
    """
    Movable   = _e(QDockWidget, "DockWidgetMovable",
                                "DockWidgetFeature.DockWidgetMovable")
    Floatable = _e(QDockWidget, "DockWidgetFloatable",
                                "DockWidgetFeature.DockWidgetFloatable")
    Closable  = _e(QDockWidget, "DockWidgetClosable",
                                "DockWidgetFeature.DockWidgetClosable")

    @classmethod
    def all(cls):
        return cls.Movable | cls.Floatable | cls.Closable


class _QWKB:
    """
    QgsWkbTypes geometry-type enums used for QgsRubberBand constructor
    and geometry-type comparisons.
    Qt5 / QGIS3: QgsWkbTypes.PolygonGeometry   (flat)
    Qt6 / QGIS4: QgsWkbTypes.GeometryType.PolygonGeometry  (scoped)
    """
    PolygonGeometry = _e(QgsWkbTypes, "PolygonGeometry",
                                      "GeometryType.PolygonGeometry")
    LineGeometry    = _e(QgsWkbTypes, "LineGeometry",
                                      "GeometryType.LineGeometry")
    PointGeometry   = _e(QgsWkbTypes, "PointGeometry",
                                      "GeometryType.PointGeometry")
    UnknownGeometry = _e(QgsWkbTypes, "UnknownGeometry",
                                      "GeometryType.UnknownGeometry")


# Public singletons
QT    = _QT()
QDOCK = _QDOCK()
QWKB  = _QWKB()


def menu_exec(menu, pos):
    """
    Show a QMenu at pos, compatible with both Qt5 (exec_) and Qt6 (exec).
    PyQt5 uses menu.exec_(pos); PyQt6 renamed it to menu.exec(pos).
    """
    if hasattr(menu, "exec_"):
        menu.exec_(pos)
    else:
        menu.exec(pos)
