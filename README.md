# Topology Checker Pro

A QGIS 4.x plugin for checking vector layer topology errors with one-click zoom-to-error navigation.

## Features

- **8 Topology Checks** across polygon, line, and point layers:
  - Null / Empty Geometry
  - Invalid Geometry (GEOS validity)
  - Self-Intersection (non-simple geometry)
  - Duplicate Geometry
  - Overlap (polygon only)
  - Gap / Unclosed Ring (polygon only)
  - Dangle / Loose Endpoint (line only)
  - Multipart Geometry

- **Zoom to Error** — double-click any row or use `⊕ Zoom to Error` to fly directly to the error on the canvas, with a flash highlight on the affected feature.

- **Prev / Next navigation** — step through errors sequentially without touching the table.

- **Background processing** — checks run in a `QThread` worker so the QGIS UI stays responsive.

- **Export to CSV** — save all detected errors (type, FID, coordinates, description).

- **Dark-themed docked panel** — designed for QGIS 4.0+ / PyQt6.

## Installation

1. Copy the `topology_checker` folder into your QGIS plugins directory:
   - Linux/macOS: `~/.local/share/QGIS/QGIS3/profiles/default/python/plugins/`
   - Windows: `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\`
2. Restart QGIS and enable the plugin under **Plugins → Manage and Install Plugins**.
3. Open via **Vector → Topology Checker Pro** or the toolbar icon.

## Usage

1. Select a vector layer from the dropdown.
2. Tick the topology checks you want to run.
3. Click **▶ Run Check**.
4. Browse results in the table — double-click a row to zoom to the error.
5. Use **◀ Prev** / **Next ▶** to step through errors sequentially.
6. Optionally export results to CSV.

## Requirements

- QGIS ≥ 4.0 (Norrköping)
- Python 3.12
- PyQt6
- No external Python dependencies

## Author

**Cyanide** (Aniket Kishor Chauhan) — <https://github.com/Aniketkishorchauhan>

## License

MIT License
