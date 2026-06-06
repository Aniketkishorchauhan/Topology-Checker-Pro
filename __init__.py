# -*- coding: utf-8 -*-
"""
Topology Checker Pro - QGIS Plugin
Checks vector layer topology and provides zoom-to-error navigation.
Author: Cyanide
"""


def classFactory(iface):
    from .topology_checker_plugin import TopologyCheckerPlugin
    return TopologyCheckerPlugin(iface)
