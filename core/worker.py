# -*- coding: utf-8 -*-
"""
worker.py
QThread worker that runs topology checks without blocking the QGIS UI.
"""

from qgis.PyQt.QtCore import QThread, pyqtSignal
from .topology_engine import TopologyEngine, TopologyError


class TopologyWorker(QThread):
    """Runs TopologyEngine.run_checks in a background thread."""

    progress = pyqtSignal(int, str)
    finished = pyqtSignal(list)   # list[TopologyError]
    error_signal = pyqtSignal(str)

    def __init__(self, layer, enabled_checks, parent=None):
        super().__init__(parent)
        self.layer = layer
        self.enabled_checks = enabled_checks
        self._engine = TopologyEngine()
        self._engine.progress.connect(self.progress)

    def run(self):
        try:
            errors = self._engine.run_checks(self.layer, self.enabled_checks)
            self.finished.emit(errors)
        except Exception as exc:
            self.error_signal.emit(str(exc))

    def cancel(self):
        self._engine.cancel()
        self.quit()
        self.wait()
