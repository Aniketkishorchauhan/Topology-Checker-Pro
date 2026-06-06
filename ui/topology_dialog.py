# -*- coding: utf-8 -*-
"""
topology_dialog.py — Topology Checker Pro
Qt5/Qt6 compatible via qgis.PyQt shim + compat.py

New in this version
───────────────────
• Persistent "all-errors" markers drawn on canvas after every run
  – each error type gets its own colour + shape
• Selected-row highlighting: bold yellow cross/outline + pulsing flash
• "Solution" panel: shows exactly what the error is and step-by-step
  manual fix instructions whenever you click a row
• Hide / Show markers toggle button
"""

from qgis.PyQt.QtCore import Qt, QSortFilterProxyModel, QTimer
from qgis.PyQt.QtGui  import QStandardItemModel, QStandardItem, QColor, QBrush
from qgis.PyQt.QtWidgets import (
    QDockWidget, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QComboBox, QCheckBox,
    QTableView, QHeaderView, QProgressBar, QGroupBox,
    QAbstractItemView, QSizePolicy, QFrame,
    QMenu, QFileDialog, QMessageBox, QTextEdit,
    QScrollArea,
)
from qgis.core import (
    QgsProject, QgsVectorLayer, QgsWkbTypes,
    QgsCoordinateTransform, QgsRectangle, QgsFeature, QgsGeometry,
)
from qgis.gui import QgsRubberBand

from ..compat import QT, QWKB, QDOCK, menu_exec
from ..core.topology_engine import TopologyError
from ..core.worker import TopologyWorker

# ── Palette ───────────────────────────────────────────────────────────────────
BG      = "#1e1e2e"
SURFACE = "#2a2a3e"
PANEL   = "#313147"
ACCENT  = "#7c6af7"
ACCENT2 = "#5de4c7"
ERR_RED = "#e84855"
GREEN   = "#a6e3a1"
TEXT    = "#cdd6f4"
MUTED   = "#6c7086"
BORDER  = "#45475a"

TYPE_COLORS = {
    TopologyError.DUPLICATE_GEOMETRY: "#f4a261",
    TopologyError.SELF_INTERSECTION:  "#e84855",
    TopologyError.INVALID_GEOMETRY:   "#e84855",
    TopologyError.OVERLAP:            "#f0a500",
    TopologyError.GAP:                "#a6e3a1",
    TopologyError.DANGLE:             "#89b4fa",
    TopologyError.MULTIPART:          "#cba6f7",
    TopologyError.NULL_GEOMETRY:      "#f38ba8",
}
TYPE_ICONS = {
    TopologyError.DUPLICATE_GEOMETRY: "⊕",
    TopologyError.SELF_INTERSECTION:  "✕",
    TopologyError.INVALID_GEOMETRY:   "⚠",
    TopologyError.OVERLAP:            "◈",
    TopologyError.GAP:                "○",
    TopologyError.DANGLE:             "⊣",
    TopologyError.MULTIPART:          "⊞",
    TopologyError.NULL_GEOMETRY:      "∅",
}

# ── Manual fix solutions ──────────────────────────────────────────────────────
SOLUTIONS = {
    TopologyError.NULL_GEOMETRY: {
        "what": "This feature exists in the attribute table but has no geometry attached to it.",
        "steps": [
            "1. Open the Attribute Table  (Layer → Open Attribute Table).",
            "2. Find FID {fid} in the table.",
            "3. If the feature is not needed → select it and press Delete.",
            "4. If geometry is needed → enable editing (pencil icon), select the row,\n"
            "   then use the Digitize tool to draw the missing geometry.",
            "5. Save edits.",
        ],
        "auto": True,
        "auto_label": "Delete empty feature",
    },
    TopologyError.INVALID_GEOMETRY: {
        "what": "The geometry fails GEOS validity tests (e.g. self-touching rings, "
                "bowtie polygons, or spikes).",
        "steps": [
            "1. Enable editing on the layer.",
            "2. Open Processing Toolbox → Vector Geometry → Fix Geometries.",
            "3. Run it on the layer (or just this feature by selecting it first).",
            "4. The output layer will have valid geometries — merge it back if needed.",
            "——  or  ——",
            "1. Select feature FID {fid} on the canvas.",
            "2. Use the Vertex Editor tool to manually move/delete the problem vertices.",
        ],
        "auto": True,
        "auto_label": "Apply makeValid()",
    },
    TopologyError.SELF_INTERSECTION: {
        "what": "The geometry crosses itself (a polygon ring or line passes through "
                "its own boundary).",
        "steps": [
            "1. Zoom to the error (already done).",
            "2. Enable editing on the layer.",
            "3. Select the Vertex Tool (V key).",
            "4. Click on feature FID {fid} to show vertices.",
            "5. Find the crossing vertices — they will appear very close together.",
            "6. Move or delete the offending vertex so the boundary no longer crosses.",
            "7. Save edits.",
        ],
        "auto": True,
        "auto_label": "Apply makeValid()",
    },
    TopologyError.DUPLICATE_GEOMETRY: {
        "what": "This feature has exactly the same geometry as another feature in the layer.",
        "steps": [
            "1. Note FID {fid} — this is the duplicate.",
            "2. Enable editing on the layer.",
            "3. Select feature FID {fid} on the canvas.",
            "4. Press Delete to remove it.",
            "5. Save edits.",
            "——  or  ——",
            "Use Vector → Geometry Tools → Delete Duplicate Geometries to remove all "
            "duplicates at once.",
        ],
        "auto": False,
        "auto_label": None,
    },
    TopologyError.OVERLAP: {
        "what": "Two polygon features share area — they overlap each other. "
                "The highlighted region is the overlapping area.",
        "steps": [
            "1. Zoom to error (already done) — the red fill shows the overlap zone.",
            "2. Decide which feature should 'own' the overlap area.",
            "3. Enable editing on the layer.",
            "4. Select the feature that should NOT have the overlap area.",
            "5. Use the Reshape Feature tool (R key) or the Vertex Editor to "
            "   cut back the boundary to remove the overlap.",
            "——  alternatively  ——",
            "Use Vector → Geoprocessing Tools → Dissolve or Union to merge the "
            "two features, then split as needed.",
        ],
        "auto": False,
        "auto_label": None,
    },
    TopologyError.GAP: {
        "what": "A polygon ring is not properly closed (start and end points differ). "
                "This usually means the polygon was digitized incorrectly.",
        "steps": [
            "1. Enable editing on the layer.",
            "2. Select the Vertex Tool (V key).",
            "3. Click on feature FID {fid}.",
            "4. Find the first and last vertex of the problem ring — they will be "
            "   slightly apart.",
            "5. Move the last vertex exactly onto the first vertex to close the ring.",
            "6. Save edits.",
        ],
        "auto": False,
        "auto_label": None,
    },
    TopologyError.DANGLE: {
        "what": "A line feature has an endpoint that is not connected to any other line. "
                "This is often a digitizing overshoot or undershoot.",
        "steps": [
            "1. Zoom to error (already done) — the marker shows the dangling endpoint.",
            "2. Enable editing on the layer.",
            "3. Select the Vertex Tool (V key).",
            "4. Click on the dangling end of feature FID {fid}.",
            "5. Drag the endpoint to snap it onto the intended connecting line.",
            "   (Enable snapping: Project → Snapping Options, set to Vertex + Edge.)",
            "6. Save edits.",
        ],
        "auto": False,
        "auto_label": None,
    },
    TopologyError.MULTIPART: {
        "what": "This feature contains multiple separate geometry parts stored as one record. "
                "Depending on your data model this may be intentional or an error.",
        "steps": [
            "1. If each part should be a separate feature:",
            "   a. Enable editing.",
            "   b. Select feature FID {fid}.",
            "   c. Edit → Split Parts (or use the Split Features tool).",
            "   d. Save edits.",
            "——  or use Auto-Fix to explode all parts automatically  ——",
            "2. If multipart is acceptable for your data, uncheck 'Multipart Geometry' "
            "   in the checks panel to suppress this warning.",
        ],
        "auto": True,
        "auto_label": "Explode to single parts",
    },
}

STYLESHEET = """
QDockWidget {{ background: {BG}; color: {TEXT}; }}
QWidget {{
    background: {BG}; color: {TEXT};
    font-family: 'Segoe UI','Consolas',monospace; font-size: 11px;
}}
QGroupBox {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 5px;
    margin-top: 10px; padding: 6px; color: {MUTED}; font-size: 10px;
}}
QGroupBox::title {{
    subcontrol-origin: margin; left: 8px; top: -1px;
    background: {SURFACE}; padding: 0 3px;
}}
QComboBox {{
    background: {PANEL}; border: 1px solid {BORDER}; border-radius: 4px;
    padding: 4px 8px; color: {TEXT}; min-height: 22px;
}}
QComboBox:hover {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{
    background: {PANEL}; border: 1px solid {BORDER};
    color: {TEXT}; selection-background-color: {ACCENT}; selection-color: #fff;
}}
QCheckBox {{ color: {TEXT}; spacing: 6px; background: transparent; }}
QCheckBox::indicator {{
    width: 13px; height: 13px; border: 1px solid {BORDER};
    border-radius: 3px; background: {PANEL};
}}
QCheckBox::indicator:checked  {{ background: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox::indicator:disabled {{ background: {BG}; border-color: {BORDER}; }}
QCheckBox:disabled {{ color: {MUTED}; }}
QPushButton {{
    background: {PANEL}; border: 1px solid {BORDER}; border-radius: 4px;
    padding: 4px 12px; color: {TEXT}; min-height: 24px;
}}
QPushButton:hover   {{ border-color: {ACCENT}; color: {ACCENT}; }}
QPushButton:pressed {{ background: {ACCENT}; color: #fff; }}
QPushButton:disabled {{ color: {MUTED}; border-color: {BORDER}; background: {SURFACE}; }}
QPushButton#runBtn {{
    background: {ACCENT}; border-color: {ACCENT}; color: #fff;
    font-weight: bold; font-size: 12px; min-height: 28px;
}}
QPushButton#runBtn:hover    {{ background: #6b5be6; border-color: #6b5be6; }}
QPushButton#runBtn:disabled {{ background: {PANEL}; color: {MUTED}; border-color: {BORDER}; }}
QPushButton#cancelBtn {{ color: {ERR_RED}; border-color: {ERR_RED}; }}
QPushButton#cancelBtn:hover {{ background: {ERR_RED}; color: #fff; }}
QPushButton#fixBtn {{
    border: 1px solid {GREEN}; color: {GREEN}; font-weight: bold;
}}
QPushButton#fixBtn:hover   {{ background: {GREEN}; color: {BG}; }}
QPushButton#fixBtn:disabled {{ color: {MUTED}; border-color: {BORDER}; }}
QPushButton#markBtn {{
    border: 1px solid {ACCENT2}; color: {ACCENT2}; font-size: 10px; min-height: 20px;
}}
QPushButton#markBtn:hover {{ background: {ACCENT2}; color: {BG}; }}
QTableView {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 4px;
    gridline-color: {BORDER}; selection-background-color: {ACCENT};
    selection-color: #fff; alternate-background-color: {PANEL}; outline: 0;
}}
QTableView::item {{ padding: 2px 4px; border: none; }}
QHeaderView::section {{
    background: {PANEL}; color: {MUTED}; border: none;
    border-right: 1px solid {BORDER}; border-bottom: 1px solid {BORDER};
    padding: 3px 6px; font-size: 10px;
}}
QScrollBar:vertical {{
    background: {BG}; width: 6px; border: none;
}}
QScrollBar::handle:vertical {{
    background: {BORDER}; border-radius: 3px; min-height: 16px;
}}
QScrollBar::handle:vertical:hover {{ background: {ACCENT}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QProgressBar {{
    background: {PANEL}; border: 1px solid {BORDER}; border-radius: 3px;
    max-height: 8px; text-align: center;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {ACCENT},stop:1 {ACCENT2});
    border-radius: 2px; margin: 1px;
}}
QTextEdit {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 4px;
    color: {TEXT}; font-size: 10px; font-family: 'Segoe UI','Arial',sans-serif;
    padding: 4px;
}}
QLabel#statusLabel  {{ color: {MUTED}; font-size: 10px; padding: 1px 0; }}
QLabel#titleLabel   {{ color: {TEXT};  font-size: 13px; font-weight: bold; }}
QFrame#sep          {{ background: {BORDER}; max-height: 1px; }}
""".format(
    BG=BG, SURFACE=SURFACE, PANEL=PANEL, ACCENT=ACCENT, ACCENT2=ACCENT2,
    ERR_RED=ERR_RED, GREEN=GREEN, TEXT=TEXT, MUTED=MUTED, BORDER=BORDER,
)


# ── Rubber-band helper ────────────────────────────────────────────────────────

def _safe_geom_type(geom):
    """Return 0=point 1=line 2=polygon, never raises."""
    try:
        t = QgsWkbTypes.geometryType(geom.wkbType())
        if t == QWKB.PolygonGeometry: return 2
        if t == QWKB.LineGeometry:    return 1
    except Exception:
        pass
    return 0


def _safe_centroid(geom):
    """Return a safe QgsPointXY centroid, never raises."""
    try:
        c = geom.centroid()
        if c and not c.isNull():
            return c.asPoint()
    except Exception:
        pass
    try:
        b = geom.boundingBox()
        return b.center()
    except Exception:
        pass
    return None


class TopologyDialog(QDockWidget):

    FIXABLE = (
        TopologyError.INVALID_GEOMETRY,
        TopologyError.SELF_INTERSECTION,
        TopologyError.MULTIPART,
        TopologyError.NULL_GEOMETRY,
    )

    def __init__(self, iface, parent=None):
        super(TopologyDialog, self).__init__("Topology Checker Pro", parent)
        self.iface   = iface
        self.canvas  = iface.mapCanvas()
        self._worker = None
        self._errors = []
        self._all_marker_bands = []   # persistent markers for ALL errors
        self._sel_bands        = []   # markers for currently selected error
        self._markers_on       = True

        self.setObjectName("TopologyCheckerProDock")
        self.setAllowedAreas(QT.LeftDockWidgetArea | QT.RightDockWidgetArea)
        self.setMinimumWidth(360)
        self.setFeatures(QDOCK.all())
        self._build_ui()
        self.setStyleSheet(STYLESHEET)
        self._populate_layers()
        QgsProject.instance().layersAdded.connect(self._populate_layers)
        QgsProject.instance().layersRemoved.connect(self._populate_layers)

    def closeEvent(self, event):
        self._clear_all_markers()
        self._clear_sel_markers()
        super(TopologyDialog, self).closeEvent(event)

    # ── helpers ───────────────────────────────────────────────────────────

    def _sep(self):
        f = QFrame(); f.setObjectName("sep"); f.setFrameShape(QT.HLine); f.setFixedHeight(1)
        return f

    # ── build UI ──────────────────────────────────────────────────────────

    def _build_ui(self):
        root = QWidget()
        self.setWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(5)

        # Title
        lbl = QLabel("TOPOLOGY CHECKER PRO")
        lbl.setObjectName("titleLabel")
        v.addWidget(lbl)
        v.addWidget(self._sep())

        # ── Layer ──────────────────────────────────────────────────────────
        grp_layer = QGroupBox("Input Layer")
        gl = QVBoxLayout(grp_layer); gl.setSpacing(3)
        self.combo_layer = QComboBox()
        self.combo_layer.setSizePolicy(QT.ExpandingPolicy, QT.FixedPolicy)
        self.combo_layer.currentIndexChanged.connect(self._on_layer_changed)
        gl.addWidget(self.combo_layer)
        self.lbl_geom_type = QLabel("--")
        self.lbl_geom_type.setObjectName("statusLabel")
        gl.addWidget(self.lbl_geom_type)
        v.addWidget(grp_layer)

        # ── Checks (2-column) ──────────────────────────────────────────────
        grp_chk = QGroupBox("Topology Checks")
        gcl = QVBoxLayout(grp_chk); gcl.setSpacing(2)
        self._check_boxes = {}
        all_checks = [
            TopologyError.NULL_GEOMETRY,      TopologyError.INVALID_GEOMETRY,
            TopologyError.SELF_INTERSECTION,  TopologyError.DUPLICATE_GEOMETRY,
            TopologyError.OVERLAP,            TopologyError.GAP,
            TopologyError.DANGLE,             TopologyError.MULTIPART,
        ]
        for i in range(0, len(all_checks), 2):
            row = QHBoxLayout(); row.setSpacing(4)
            for check in all_checks[i:i+2]:
                icon = TYPE_ICONS.get(check, "")
                cb   = QCheckBox("{} {}".format(icon, check))
                cb.setChecked(True)
                self._check_boxes[check] = cb
                row.addWidget(cb, 1)
            gcl.addLayout(row)
        sel_row = QHBoxLayout(); sel_row.setSpacing(4)
        ba = QPushButton("All");  ba.setFixedHeight(20); ba.setStyleSheet("font-size:10px;padding:1px 8px;"); ba.clicked.connect(self._select_all_checks)
        bn = QPushButton("None"); bn.setFixedHeight(20); bn.setStyleSheet("font-size:10px;padding:1px 8px;"); bn.clicked.connect(self._clear_all_checks)
        sel_row.addWidget(ba); sel_row.addWidget(bn); sel_row.addStretch()
        gcl.addLayout(sel_row)
        v.addWidget(grp_chk)

        # ── Run / Cancel ───────────────────────────────────────────────────
        rc = QHBoxLayout()
        self.btn_run    = QPushButton("▶  Run Check"); self.btn_run.setObjectName("runBtn");    self.btn_run.clicked.connect(self._run_check)
        self.btn_cancel = QPushButton("■  Cancel");    self.btn_cancel.setObjectName("cancelBtn"); self.btn_cancel.setEnabled(False); self.btn_cancel.clicked.connect(self._cancel_check)
        rc.addWidget(self.btn_run, 3); rc.addWidget(self.btn_cancel, 1)
        v.addLayout(rc)

        self.progress_bar = QProgressBar(); self.progress_bar.setValue(0); self.progress_bar.setTextVisible(False)
        v.addWidget(self.progress_bar)
        self.lbl_status = QLabel("Ready."); self.lbl_status.setObjectName("statusLabel")
        v.addWidget(self.lbl_status)

        # Auto-fix checkbox
        self.chk_auto_fix = QCheckBox("Auto-fix after check  (Invalid, Self-Intersection, Multipart)")
        self.chk_auto_fix.setChecked(False)
        v.addWidget(self.chk_auto_fix)

        v.addWidget(self._sep())

        # ── Results toolbar ────────────────────────────────────────────────
        rh = QHBoxLayout(); rh.setSpacing(4)
        self.lbl_results = QLabel("Errors: --")
        self.lbl_results.setStyleSheet("font-weight:bold;color:{};".format(TEXT))
        rh.addWidget(self.lbl_results); rh.addStretch()

        self.btn_markers = QPushButton("Hide Markers")
        self.btn_markers.setObjectName("markBtn")
        self.btn_markers.setEnabled(False)
        self.btn_markers.setFixedHeight(22)
        self.btn_markers.clicked.connect(self._toggle_markers)

        self.btn_export = QPushButton("Export CSV")
        self.btn_export.setEnabled(False); self.btn_export.setFixedHeight(22)
        self.btn_export.setStyleSheet("font-size:10px;padding:2px 6px;")
        self.btn_export.clicked.connect(self._export_errors)

        self.btn_clear = QPushButton("Clear")
        self.btn_clear.setEnabled(False); self.btn_clear.setFixedHeight(22)
        self.btn_clear.setStyleSheet("font-size:10px;padding:2px 6px;")
        self.btn_clear.clicked.connect(self._clear_results)

        rh.addWidget(self.btn_markers); rh.addWidget(self.btn_export); rh.addWidget(self.btn_clear)
        v.addLayout(rh)

        # ── Table ──────────────────────────────────────────────────────────
        self._model = QStandardItemModel(0, 4)
        self._model.setHorizontalHeaderLabels(["", "Type", "FID", "Description"])
        self._proxy = QSortFilterProxyModel()
        self._proxy.setSourceModel(self._model)
        self._proxy.setFilterCaseSensitivity(QT.CaseInsensitive)
        self._proxy.setFilterKeyColumn(-1)

        self.table = QTableView()
        self.table.setModel(self._proxy)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QT.SelectRows)
        self.table.setEditTriggers(QT.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(20)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QT.ResizeToContents)
        hh.setSectionResizeMode(1, QT.ResizeToContents)
        hh.setSectionResizeMode(2, QT.ResizeToContents)
        hh.setSectionResizeMode(3, QT.Stretch)
        hh.setHighlightSections(False)
        self.table.setContextMenuPolicy(QT.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_context_menu)
        self.table.clicked.connect(self._on_row_click)
        self.table.doubleClicked.connect(self._on_row_double_click)
        self.table.setMinimumHeight(120)
        self.table.setSizePolicy(QT.ExpandingPolicy, QT.ExpandingPolicy)
        v.addWidget(self.table, 1)

        # ── Navigation + Fix ───────────────────────────────────────────────
        nv = QHBoxLayout(); nv.setSpacing(4)
        self.btn_prev = QPushButton("< Prev");      self.btn_prev.setEnabled(False);  self.btn_prev.clicked.connect(self._zoom_prev)
        self.btn_zoom = QPushButton("Zoom to Error"); self.btn_zoom.setEnabled(False); self.btn_zoom.clicked.connect(self._zoom_selected)
        self.btn_zoom.setStyleSheet("border-color:{A};color:{A};".format(A=ACCENT))
        self.btn_next = QPushButton("Next >");      self.btn_next.setEnabled(False);  self.btn_next.clicked.connect(self._zoom_next)
        self.btn_fix  = QPushButton("⚙ Fix");        self.btn_fix.setObjectName("fixBtn"); self.btn_fix.setEnabled(False); self.btn_fix.clicked.connect(self._fix_selected)
        nv.addWidget(self.btn_prev, 1); nv.addWidget(self.btn_zoom, 2)
        nv.addWidget(self.btn_next, 1); nv.addWidget(self.btn_fix, 1)
        v.addLayout(nv)

        # ── Solution panel ─────────────────────────────────────────────────
        self.grp_solution = QGroupBox("What is this error & how to fix it")
        sl = QVBoxLayout(self.grp_solution); sl.setSpacing(4)

        self.lbl_solution_title = QLabel("")
        self.lbl_solution_title.setStyleSheet(
            "font-weight:bold; color:{}; font-size:11px;".format(ACCENT2))
        self.lbl_solution_title.setWordWrap(True)
        sl.addWidget(self.lbl_solution_title)

        self.txt_solution = QTextEdit()
        self.txt_solution.setReadOnly(True)
        self.txt_solution.setMinimumHeight(100)
        self.txt_solution.setMaximumHeight(200)
        sl.addWidget(self.txt_solution)

        v.addWidget(self.grp_solution)
        self.grp_solution.setVisible(False)   # hidden until a row is selected

    # ── Layers ────────────────────────────────────────────────────────────

    def _populate_layers(self, *args):
        self.combo_layer.blockSignals(True)
        prev = self.combo_layer.currentData()
        self.combo_layer.clear()
        for layer in QgsProject.instance().mapLayers().values():
            if isinstance(layer, QgsVectorLayer) and layer.isValid():
                self.combo_layer.addItem(layer.name(), layer.id())
        idx = self.combo_layer.findData(prev)
        if idx >= 0: self.combo_layer.setCurrentIndex(idx)
        self.combo_layer.blockSignals(False)
        self._on_layer_changed()

    def _current_layer(self):
        lid = self.combo_layer.currentData()
        return QgsProject.instance().mapLayer(lid) if lid else None

    def _on_layer_changed(self, *args):
        layer = self._current_layer()
        if layer is None:
            self.lbl_geom_type.setText("--"); self._update_checks(None); return
        gt = QgsWkbTypes.geometryDisplayString(QgsWkbTypes.geometryType(layer.wkbType()))
        self.lbl_geom_type.setText("Type: {}   Features: {:,}".format(gt, layer.featureCount()))
        self._update_checks(layer)

    def _update_checks(self, layer):
        from ..core.topology_engine import TopologyEngine
        if layer is None:
            for cb in self._check_boxes.values(): cb.setEnabled(False); return
        gt = QgsWkbTypes.geometryType(layer.wkbType())
        allowed = (TopologyEngine.CHECKS_POLYGON if gt == QWKB.PolygonGeometry
                   else TopologyEngine.CHECKS_LINE if gt == QWKB.LineGeometry
                   else TopologyEngine.CHECKS_POINT)
        for check, cb in self._check_boxes.items():
            cb.setEnabled(check in allowed); cb.setChecked(check in allowed)

    # ── Run ───────────────────────────────────────────────────────────────

    def _get_enabled_checks(self):
        return [c for c, cb in self._check_boxes.items() if cb.isChecked() and cb.isEnabled()]

    def _run_check(self):
        layer = self._current_layer()
        if not layer:                         self.lbl_status.setText("No layer selected."); return
        enabled = self._get_enabled_checks()
        if not enabled:                       self.lbl_status.setText("No checks selected."); return
        self._clear_results()
        self.btn_run.setEnabled(False); self.btn_cancel.setEnabled(True)
        self.progress_bar.setValue(0);  self.lbl_status.setText("Running...")
        self._worker = TopologyWorker(layer, enabled)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.error_signal.connect(lambda m: self.lbl_status.setText("Error: " + m))
        self._worker.start()

    def _cancel_check(self):
        if self._worker: self._worker.cancel()
        self.lbl_status.setText("Cancelled.")
        self.btn_run.setEnabled(True); self.btn_cancel.setEnabled(False)

    def _on_progress(self, pct, msg):
        self.progress_bar.setValue(pct); self.lbl_status.setText(msg)

    def _on_finished(self, errors):
        self._errors = errors
        self._populate_table(errors)
        if errors:
            self._draw_all_markers(errors)
            self.btn_markers.setEnabled(True)
            self.btn_markers.setText("Hide Markers")
            self._markers_on = True
        n = len(errors)
        self.lbl_results.setText("Errors: {}".format(n))
        self.lbl_status.setText(
            "{} error(s) found — markers drawn on canvas.".format(n)
            if n else "No errors — layer is clean!")
        self.progress_bar.setValue(100)
        self.btn_export.setEnabled(n > 0); self.btn_clear.setEnabled(n > 0)
        self.btn_prev.setEnabled(n > 0);   self.btn_next.setEnabled(n > 0)
        self.btn_run.setEnabled(True);     self.btn_cancel.setEnabled(False)
        if n > 0 and self.chk_auto_fix.isChecked():
            self._fix_all_fixable()

    # ── Table ─────────────────────────────────────────────────────────────

    def _populate_table(self, errors):
        self._model.setRowCount(0)
        for i, err in enumerate(errors):
            color = QColor(TYPE_COLORS.get(err.error_type, TEXT))
            icon  = TYPE_ICONS.get(err.error_type, "•")
            items = [
                QStandardItem(icon),
                QStandardItem(err.error_type),
                QStandardItem(str(err.fid)),
                QStandardItem(err.description),
            ]
            for item in items:
                item.setForeground(QBrush(color))
                item.setData(i, QT.UserRole)
            self._model.appendRow(items)

    # ── Persistent "all errors" markers ───────────────────────────────────

    def _draw_all_markers(self, errors):
        """Draw one small marker per error in its type colour."""
        self._clear_all_markers()
        layer = self._current_layer()
        proj_crs = QgsProject.instance().crs()

        for err in errors:
            geom = self._transform_geom(err.geometry, layer, proj_crs)
            if geom is None: continue
            color = QColor(TYPE_COLORS.get(err.error_type, TEXT))
            fill  = QColor(color); fill.setAlpha(50)

            gt = _safe_geom_type(geom)
            if gt == 2:
                # Polygon overlap — shade the area
                rb = QgsRubberBand(self.canvas, QWKB.PolygonGeometry)
                rb.setColor(color); rb.setFillColor(fill); rb.setWidth(2)
                rb.addGeometry(geom, None)
                self._all_marker_bands.append(rb)
            # Always add a cross+circle at the centroid
            pt = _safe_centroid(geom)
            if pt is None: continue
            mu = self._marker_mu(12)
            # Cross
            from qgis.core import QgsPointXY
            h = [[QgsPointXY(pt.x()-mu, pt.y()), QgsPointXY(pt.x()+mu, pt.y())]]
            vt= [[QgsPointXY(pt.x(), pt.y()-mu), QgsPointXY(pt.x(), pt.y()+mu)]]
            cross_geom = QgsGeometry.fromMultiPolylineXY(h + vt)
            rb_cross = QgsRubberBand(self.canvas, QWKB.LineGeometry)
            rb_cross.setColor(color); rb_cross.setWidth(2)
            rb_cross.setToGeometry(cross_geom, None)
            self._all_marker_bands.append(rb_cross)
            # Circle dot
            rb_dot = QgsRubberBand(self.canvas, QWKB.PointGeometry)
            rb_dot.setColor(color)
            rb_dot.setIcon(QgsRubberBand.ICON_CIRCLE)
            rb_dot.setIconSize(10)
            rb_dot.addPoint(pt)
            self._all_marker_bands.append(rb_dot)

        self.canvas.refresh()

    def _clear_all_markers(self):
        for rb in self._all_marker_bands:
            try: rb.reset(); self.canvas.scene().removeItem(rb)
            except Exception: pass
        self._all_marker_bands = []

    def _toggle_markers(self):
        if self._markers_on:
            self._clear_all_markers(); self._markers_on = False
            self.btn_markers.setText("Show Markers")
        else:
            self._draw_all_markers(self._errors); self._markers_on = True
            self.btn_markers.setText("Hide Markers")
        self.canvas.refresh()

    # ── Selected-error highlight ──────────────────────────────────────────

    def _clear_sel_markers(self):
        for rb in self._sel_bands:
            try: rb.reset(); self.canvas.scene().removeItem(rb)
            except Exception: pass
        self._sel_bands = []

    def _highlight_selected(self, err):
        """Big yellow cross + feature outline for the selected error."""
        self._clear_sel_markers()
        layer    = self._current_layer()
        proj_crs = QgsProject.instance().crs()
        geom = self._transform_geom(err.geometry, layer, proj_crs)

        # ── error location marker ─────────────────────────────────────────
        if geom and not geom.isNull():
            gt = _safe_geom_type(geom)
            yellow     = QColor(255, 220, 0, 230)
            yellow_fill= QColor(255, 220, 0,  50)

            if gt == 2:
                rb = QgsRubberBand(self.canvas, QWKB.PolygonGeometry)
                rb.setColor(yellow); rb.setFillColor(yellow_fill); rb.setWidth(3)
                rb.addGeometry(geom, None)
                self._sel_bands.append(rb)

            pt = _safe_centroid(geom)
            if pt:
                mu = self._marker_mu(20)
                from qgis.core import QgsPointXY
                h  = [[QgsPointXY(pt.x()-mu, pt.y()), QgsPointXY(pt.x()+mu, pt.y())]]
                vt = [[QgsPointXY(pt.x(), pt.y()-mu), QgsPointXY(pt.x(), pt.y()+mu)]]
                rb_c = QgsRubberBand(self.canvas, QWKB.LineGeometry)
                rb_c.setColor(yellow); rb_c.setWidth(3)
                rb_c.setToGeometry(QgsGeometry.fromMultiPolylineXY(h+vt), None)
                self._sel_bands.append(rb_c)
                rb_d = QgsRubberBand(self.canvas, QWKB.PointGeometry)
                rb_d.setColor(yellow)
                rb_d.setIcon(QgsRubberBand.ICON_CIRCLE)
                rb_d.setIconSize(22)
                rb_d.addPoint(pt)
                self._sel_bands.append(rb_d)

        # ── feature outline ───────────────────────────────────────────────
        if layer and err.fid >= 0:
            feat = next(layer.getFeatures("$id = {}".format(err.fid)), None)
            if feat:
                fgeom = self._transform_geom(feat.geometry(), layer, proj_crs)
                if fgeom and not fgeom.isNull():
                    gt2 = _safe_geom_type(fgeom)
                    wtype = (QWKB.PolygonGeometry if gt2 == 2
                             else QWKB.LineGeometry if gt2 == 1
                             else QWKB.PointGeometry)
                    rb_feat = QgsRubberBand(self.canvas, wtype)
                    rb_feat.setColor(QColor("#ffaa00"))
                    rb_feat.setFillColor(QColor(255, 170, 0, 30))
                    rb_feat.setWidth(2)
                    rb_feat.addGeometry(fgeom, None)
                    self._sel_bands.append(rb_feat)

        self.canvas.refresh()

    # ── Zoom ──────────────────────────────────────────────────────────────

    def _zoom_to_error(self, err):
        layer    = self._current_layer()
        proj_crs = QgsProject.instance().crs()

        # Null geometry — no bbox, open attribute table
        if err.error_type == TopologyError.NULL_GEOMETRY:
            self.lbl_status.setText("FID {} has no geometry — opening attribute table.".format(err.fid))
            if layer and err.fid >= 0:
                layer.selectByIds([err.fid])
                self.iface.showAttributeTable(layer)
            self._highlight_selected(err)
            self._show_solution(err)
            return

        bbox = err.bbox
        if bbox is None:
            self.lbl_status.setText("No geometry to zoom to."); return

        # Scale bbox so tiny point errors get a reasonable view
        if layer and layer.isValid():
            ext_size = min(layer.extent().width(), layer.extent().height())
            if ext_size > 0:
                half = ext_size * 0.005
                cx, cy = bbox.center().x(), bbox.center().y()
                cur_half = max(bbox.width(), bbox.height()) / 2.0
                if half > cur_half:
                    bbox = QgsRectangle(cx-half, cy-half, cx+half, cy+half)

        # Transform bbox to project CRS
        if layer:
            lcrs = layer.crs(); pcrs = QgsProject.instance().crs()
            if lcrs != pcrs and lcrs.isValid() and pcrs.isValid():
                xf = QgsCoordinateTransform(lcrs, pcrs, QgsProject.instance())
                try: bbox = xf.transformBoundingBox(bbox)
                except Exception: pass

        self.canvas.setExtent(bbox)
        self.canvas.refresh()

        if layer and err.fid >= 0:
            layer.selectByIds([err.fid])
            try:
                self.iface.mapCanvas().flashFeatureIds(
                    layer, [err.fid],
                    startColor=QColor(ACCENT), endColor=QColor(ACCENT2),
                    flashes=3, duration=500)
            except Exception: pass

        self._highlight_selected(err)
        self._show_solution(err)
        self.lbl_status.setText("Zoomed to {} — FID {}".format(err.error_type, err.fid))

    def _selected_ei(self):
        idx = self.table.currentIndex()
        if not idx.isValid(): return -1
        src  = self._proxy.mapToSource(idx)
        item = self._model.item(src.row(), 0)
        return item.data(QT.UserRole) if item else -1

    def _zoom_selected(self):
        ei = self._selected_ei()
        if 0 <= ei < len(self._errors): self._zoom_to_error(self._errors[ei])
        else: self.lbl_status.setText("Select an error first.")

    def _zoom_prev(self):
        rows = self._proxy.rowCount()
        if not rows: return
        cur = self.table.currentIndex()
        self._go_to((cur.row()-1) % rows if cur.isValid() else rows-1)

    def _zoom_next(self):
        rows = self._proxy.rowCount()
        if not rows: return
        cur = self.table.currentIndex()
        self._go_to((cur.row()+1) % rows if cur.isValid() else 0)

    def _go_to(self, row):
        idx = self._proxy.index(row, 0)
        self.table.setCurrentIndex(idx); self.table.scrollTo(idx)
        self.btn_zoom.setEnabled(True);  self._zoom_selected()

    def _on_row_click(self, _):
        ei = self._selected_ei()
        if ei < 0: return
        err = self._errors[ei]
        self.btn_zoom.setEnabled(True)
        self.btn_fix.setEnabled(err.error_type in self.FIXABLE)
        self._highlight_selected(err)
        self._show_solution(err)

    def _on_row_double_click(self, _):
        self.btn_zoom.setEnabled(True); self._zoom_selected()

    # ── Solution panel ────────────────────────────────────────────────────

    def _show_solution(self, err):
        sol = SOLUTIONS.get(err.error_type)
        if sol is None:
            self.grp_solution.setVisible(False); return

        self.grp_solution.setVisible(True)
        color = TYPE_COLORS.get(err.error_type, ACCENT2)
        icon  = TYPE_ICONS.get(err.error_type, "")

        self.lbl_solution_title.setText(
            '<span style="color:{c}">{i} {t}</span>  —  FID {f}'.format(
                c=color, i=icon, t=err.error_type, f=err.fid)
        )

        # Build rich text body
        fid = err.fid
        what  = sol["what"]
        steps = "\n".join(s.format(fid=fid) for s in sol["steps"])
        auto_note = ""
        if sol["auto"]:
            auto_note = (
                "\n\n✅  AUTO-FIX AVAILABLE\n"
                "Click  ⚙ Fix  button or right-click → Fix to apply:\n"
                "  → {}".format(sol["auto_label"])
            )

        body = "WHAT IS THIS?\n{}\n\nHOW TO FIX MANUALLY:\n{}{}".format(
            what, steps, auto_note
        )
        self.txt_solution.setPlainText(body)

    # ── Context menu ──────────────────────────────────────────────────────

    def _table_context_menu(self, pos):
        idx = self.table.indexAt(pos)
        if not idx.isValid(): return
        src  = self._proxy.mapToSource(idx)
        item = self._model.item(src.row(), 0)
        if not item: return
        ei  = item.data(QT.UserRole)
        err = self._errors[ei] if 0 <= ei < len(self._errors) else None

        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu{{background:{P};color:{T};border:1px solid {B};}}"
            "QMenu::item{{padding:5px 18px;}}"
            "QMenu::item:selected{{background:{A};color:#fff;}}".format(
                P=PANEL, T=TEXT, B=BORDER, A=ACCENT)
        )
        menu.addAction("Zoom to Error").triggered.connect(self._zoom_selected)
        if err and err.fid >= 0:
            menu.addAction("Select Feature in Layer").triggered.connect(
                lambda c=False, e=err: self._sel_feat(e))
        if err and err.error_type in self.FIXABLE:
            menu.addSeparator()
            menu.addAction("⚙ Fix This Error").triggered.connect(self._fix_selected)
        menu_exec(menu, self.table.viewport().mapToGlobal(pos))

    def _sel_feat(self, err):
        layer = self._current_layer()
        if layer: layer.selectByIds([err.fid])

    # ── Fix ───────────────────────────────────────────────────────────────

    def _fix_selected(self):
        ei = self._selected_ei()
        if not (0 <= ei < len(self._errors)):
            self.lbl_status.setText("Select an error first."); return
        err   = self._errors[ei]
        layer = self._current_layer()
        if not layer or err.error_type not in self.FIXABLE: return
        fixed, msg = self._apply_fix(layer, err)
        self.lbl_status.setText(msg)
        if fixed:
            self._errors.pop(ei)
            self._populate_table(self._errors)
            self._clear_sel_markers()
            if self._markers_on: self._draw_all_markers(self._errors)
            n = len(self._errors)
            self.lbl_results.setText("Errors: {}".format(n))
            self.btn_fix.setEnabled(False)
            self.grp_solution.setVisible(False)

    def _fix_all_fixable(self):
        layer = self._current_layer()
        if not layer: return
        fixable = [e for e in self._errors if e.error_type in self.FIXABLE]
        if not fixable: self.lbl_status.setText("No auto-fixable errors."); return
        null_errs = [e for e in fixable if e.error_type == TopologyError.NULL_GEOMETRY]
        if null_errs:
            reply = QMessageBox.question(
                self, "Delete Empty Features",
                "{} feature(s) have no geometry and will be deleted. Proceed?".format(len(null_errs)),
                QMessageBox.Yes | QMessageBox.No)
            if reply != QMessageBox.Yes:
                fixable = [e for e in fixable if e.error_type != TopologyError.NULL_GEOMETRY]
        fixed = 0
        for err in fixable:
            if err.error_type == TopologyError.NULL_GEOMETRY:
                layer.startEditing()
                if layer.deleteFeature(err.fid): layer.commitChanges(); fixed += 1
                else: layer.rollBack()
            else:
                ok, _ = self._apply_fix(layer, err)
                if ok: fixed += 1
        self._errors = [e for e in self._errors if e not in fixable]
        self._populate_table(self._errors)
        self._clear_sel_markers()
        if self._markers_on: self._draw_all_markers(self._errors)
        n = len(self._errors)
        self.lbl_results.setText("Errors: {}".format(n))
        self.lbl_status.setText("Auto-fixed {} error(s).".format(fixed))
        layer.triggerRepaint()

    def _apply_fix(self, layer, err):
        fid = err.fid
        if err.error_type == TopologyError.NULL_GEOMETRY:
            reply = QMessageBox.question(
                self, "Delete Empty Feature",
                "FID {} has no geometry. Delete this feature?".format(fid),
                QMessageBox.Yes | QMessageBox.No)
            if reply != QMessageBox.Yes: return False, "Skipped."
            layer.startEditing()
            ok = layer.deleteFeature(fid)
            if ok: layer.commitChanges(); return True, "Deleted FID {}.".format(fid)
            layer.rollBack(); return False, "Could not delete FID {}.".format(fid)

        if err.error_type in (TopologyError.INVALID_GEOMETRY, TopologyError.SELF_INTERSECTION):
            feat = next(layer.getFeatures("$id = {}".format(fid)), None)
            if not feat: return False, "FID {} not found.".format(fid)
            fixed_geom = feat.geometry().makeValid()
            if not fixed_geom or fixed_geom.isNull():
                return False, "makeValid() returned null for FID {}.".format(fid)
            layer.startEditing()
            ok = layer.changeGeometry(fid, fixed_geom)
            if ok: layer.commitChanges(); return True, "Fixed {} on FID {}.".format(err.error_type, fid)
            layer.rollBack(); return False, "changeGeometry failed for FID {}.".format(fid)

        if err.error_type == TopologyError.MULTIPART:
            feat = next(layer.getFeatures("$id = {}".format(fid)), None)
            if not feat: return False, "FID {} not found.".format(fid)
            geom = feat.geometry()
            if not geom.isMultipart(): return False, "FID {} is no longer multipart.".format(fid)
            raw   = geom.constGet()
            parts = [QgsGeometry(raw.geometryN(k).clone()) for k in range(raw.numGeometries())]
            if len(parts) <= 1: return False, "FID {} has only 1 part.".format(fid)
            layer.startEditing()
            if not layer.changeGeometry(fid, parts[0]):
                layer.rollBack(); return False, "Could not update FID {}.".format(fid)
            for pg in parts[1:]:
                nf = QgsFeature(layer.fields())
                nf.setAttributes(feat.attributes())
                nf.setGeometry(pg)
                layer.addFeature(nf)
            layer.commitChanges()
            return True, "Exploded FID {} into {} parts.".format(fid, len(parts))

        return False, "No fix available for {}.".format(err.error_type)

    # ── Misc ──────────────────────────────────────────────────────────────

    def _select_all_checks(self):
        for cb in self._check_boxes.values():
            if cb.isEnabled(): cb.setChecked(True)

    def _clear_all_checks(self):
        for cb in self._check_boxes.values(): cb.setChecked(False)

    def _clear_results(self):
        self._clear_all_markers(); self._clear_sel_markers()
        self._errors = []; self._model.setRowCount(0)
        self.lbl_results.setText("Errors: --")
        self.grp_solution.setVisible(False)
        self.btn_markers.setEnabled(False); self.btn_markers.setText("Hide Markers")
        self.btn_export.setEnabled(False);  self.btn_clear.setEnabled(False)
        self.btn_zoom.setEnabled(False);    self.btn_fix.setEnabled(False)
        self.btn_prev.setEnabled(False);    self.btn_next.setEnabled(False)
        self.progress_bar.setValue(0);      self.lbl_status.setText("Ready.")

    def _export_errors(self):
        if not self._errors: return
        path, _ = QFileDialog.getSaveFileName(self, "Export Errors", "", "CSV Files (*.csv)")
        if not path: return
        try:
            import csv
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["#","Error Type","FID","Layer","Description","Auto-Fix","X","Y"])
                for i, err in enumerate(self._errors):
                    cx = cy = ""
                    if err.geometry and not err.geometry.isNull():
                        pt = err.geometry.centroid().asPoint()
                        cx, cy = "{:.6f}".format(pt.x()), "{:.6f}".format(pt.y())
                    w.writerow([i+1, err.error_type, err.fid, err.layer_name,
                                err.description,
                                "Yes" if err.error_type in self.FIXABLE else "No",
                                cx, cy])
            QMessageBox.information(self, "Exported",
                "{} rows → {}".format(len(self._errors), path))
        except Exception as ex:
            QMessageBox.critical(self, "Export Error", str(ex))

    # ── geometry / CRS helpers ────────────────────────────────────────────

    def _transform_geom(self, geom, layer, proj_crs):
        if geom is None or geom.isNull(): return None
        g = QgsGeometry(geom)
        if layer and layer.crs().isValid() and proj_crs.isValid():
            if layer.crs() != proj_crs:
                xf = QgsCoordinateTransform(layer.crs(), proj_crs, QgsProject.instance())
                try: g.transform(xf)
                except Exception: pass
        return g

    def _marker_mu(self, px=12):
        """Convert px to map units."""
        try:   return max(self.canvas.mapUnitsPerPixel() * px, 1e-8)
        except Exception: return px
