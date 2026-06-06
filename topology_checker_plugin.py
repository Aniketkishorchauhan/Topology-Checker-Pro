# -*- coding: utf-8 -*-
"""
topology_checker_plugin.py
Main plugin class — Qt5/Qt6 compatible via qgis.PyQt shim + compat.py.
Author: Cyanide
"""

import os
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction
from qgis.PyQt.QtCore import Qt

from .compat import QT

PLUGIN_DIR = os.path.dirname(__file__)


class TopologyCheckerPlugin:

    def __init__(self, iface):
        self.iface = iface
        self._dock   = None
        self._action = None

    def initGui(self):
        icon_path = os.path.join(PLUGIN_DIR, "resources", "icon.png")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()

        self._action = QAction(icon, "Topology Checker Pro", self.iface.mainWindow())
        self._action.setCheckable(True)
        self._action.triggered.connect(self._toggle_dock)
        self.iface.addToolBarIcon(self._action)
        self.iface.addPluginToVectorMenu("&Topology Checker Pro", self._action)

    def unload(self):
        if self._dock:
            self.iface.removeDockWidget(self._dock)
            self._dock.deleteLater()
            self._dock = None
        if self._action:
            self.iface.removeToolBarIcon(self._action)
            self.iface.removePluginVectorMenu("&Topology Checker Pro", self._action)
            self._action = None

    def _toggle_dock(self, checked):
        if checked:
            if self._dock is None:
                from .ui.topology_dialog import TopologyDialog
                self._dock = TopologyDialog(self.iface, self.iface.mainWindow())
                self.iface.addDockWidget(QT.RightDockWidgetArea, self._dock)
                self._dock.visibilityChanged.connect(self._on_dock_visibility)
            self._dock.show()
        else:
            if self._dock:
                self._dock.hide()

    def _on_dock_visibility(self, visible):
        if self._action:
            self._action.setChecked(visible)
