# Plot Digitizer

A single-page **Streamlit** app that turns an image of a graph back into numbers.
Upload a scan or screenshot of a plot, calibrate the axes with three clicks (typing each
point's value), click on the data, and download the points as a CSV. Graphs can be stored
and reopened later, and the whole app has a dark mode.

> NE 111 term project · Python + HTML + CSS · hosted on Streamlit Community Cloud

**Author:** *(Ihan Vítor Oliveira Damasceno dos Santos)*  
**Live app:** https://plot-digitizer-d93npitkbgraw26jap9bjp.streamlit.app/ *

---

## Features

| Requirement | How the app does it |
|---|---|
| Upload dialogue for PNG, JPG, GIF, TIFF | The sidebar uploader (also BMP and WebP) is the only way to bring in a graph. Its **Upload** button stays visible all the time; each new upload opens straight away. Multi-frame GIF/TIFF use frame 1; EXIF rotation is honoured |
| Colour **and** greyscale images | 8-bit, 16-bit and floating-point greyscale (e.g. 16-bit TIFF), palette, transparent and CMYK images are normalised; optional greyscale / invert / auto-contrast / contrast / brightness view filters |
| Two phases | **Phase 1 – Calibrate:** click the origin, a point on the x-axis and a point on the y-axis. After each click a box opens on the image to **type that point's value** and choose a **linear or log** scale. **Phase 2 – Digitize** stays locked until all three points are placed *and* have valid values |
| Name the x and y values | Axis names (with the axis scales and the image & view options) sit under **Axes & image options** right below the image, and are used in the table, CSV and readouts |
| Multiple named datasets | **New dataset**, rename, recolour, switch the active dataset |
| Linear, logarithmic and semi-log axes | Each axis can be Linear or Log independently (lin–lin, semi-log x, semi-log y, log–log); log values must be > 0 |
| Rotated scans | The calibration is an affine map built from the three clicked points, so tilted (and slightly skewed) scans are handled exactly. The detected tilt is reported, and “Straighten view” can level the view |
| Points overlaid while clicking | Markers appear instantly; every dataset has its own colour |
| Undo points / delete datasets | Undo & redo (in the canvas toolbar, or Ctrl+Z / Ctrl+Y), right-click a point to delete it, drag a point to move it, clear or delete a dataset (also undoable) |
| CSV download in the required format | Row 1 = dataset names, row 2 = axis names, then the x/y values in click order (see below). The same table can also be downloaded as an Excel workbook (.xlsx) |
| Zoom with coordinates on the picture | Mouse-wheel / pinch / button zoom, pan, a magnifying loupe, pixel rulers, a calibrated coordinate grid with data labels and a live cursor readout in pixel **and** data coordinates |
| Live CSV table that edits the graph | The points table is editable: changing a value moves the marker on the image; rows can be added or deleted |
| Store previous graphs | **Store this graph** keeps the image with its reference points, values and datasets in **Stored graphs** (with thumbnails). **Open** brings a graph back exactly as it was; graphs are also stored automatically when you switch to another one. The library can be downloaded as one `.json` file and imported again later |
| Dark mode | **Dark mode** toggle next to the title switches the page, the widgets and the canvas to warm dark colours |
| Streamlit Community Cloud, single page | `app.py` is the only page; `requirements.txt` lists the dependencies |

### Design

A minimal, warm look: linen surfaces, ink-coloured text, hairline borders and a single
forest-green accent (`#2F6B4F`), with serif headings (Source Serif) over a sans-serif body
(Source Sans). There are no gradients and no emoji. The theme lives in
`.streamlit/config.toml`, `assets/styles.css` and `assets/dark.css`, and the canvas uses the
same colours (`digitizer/frontend/style.css`).

* **One of everything.** The phase is shown once (the phase switch), Undo/Redo appear once
  (in the canvas toolbar, next to the image), and each reference point has one button that
  shows its value and a check mark once it is done.
* **Readable.** Body text, captions and labels reach at least 4.5:1 contrast (WCAG AA), and
  the off state of toggles and radios at least 3:1, in light and dark mode.
* **Dataset colours** (green, violet, rose, ochre, teal, terracotta, slate, brick) are muted
  but distinct. Each has at least 3:1 contrast on a white plot, and neighbouring colours stay
  apart for colour-blind readers (simulated protanopia and deuteranopia).
* **Responsive.** Rows of controls wrap instead of squeezing, the progress steps fold into
  two rows on narrow screens, and the magnifier shrinks on small canvases.

### CSV format

```text
Dataset 1,,Dataset 2,,Dataset 3,
x-label,y-label,x-label,y-label,x-label,y-label
0,2,3,1,5,2
1,4,2,2,4,4
2,6,5,2,3,1
```

Datasets sit side by side (two columns each); shorter datasets are padded with empty cells.
Numbers use a chosen number of significant figures (default 6), and each dataset can be
sorted by x (**Export options** in the sidebar).

### Opening the data in Excel

Excel opens a CSV with the computer's regional settings. Where the list separator is `;`
and the decimal mark is `,` (for example in Brazil and much of Europe), every row of a
comma-separated file lands in column A as plain text. Use **Download for Excel (.xlsx)**
instead: it is the same table as a real workbook, so it opens the same way everywhere.
- Values are stored as numbers, so they show with your own decimal mark.
- Each dataset name sits over its two columns, underlined in the dataset's colour.
- Columns are sized to fit, and the two header rows stay in view while you scroll.
- Symbols such as µ or ² come through intact.

---

## Using the app

1. **Upload** an image with the big **Upload** button on the start page (you can also drop
   the file on it) or with **Upload a graph** in the sidebar (the sidebar holds only
   uploading, Stored graphs and Export options). Name the axes and pick their scales
   under **Axes & image options** below the image.
2. **Phase 1 – Calibrate.** Click the **origin** (where the axes cross). A box opens next to
   the point: type `x₀` and `y₀` (e.g. `0`, `1e-3` or `10^4`), pick Linear or Log for each
   axis and press **Enter**. Do the same for a point **on the x-axis** (`x₁`) and a point
   **on the y-axis** (`y₁`). Before confirming you can click elsewhere to move the point.
   Click a placed point later to edit its value, or drag it to fine-tune its position.
   Phase 2 unlocks automatically once all three points have valid values.
3. **Phase 2 – Digitize.** Click on the curve to add points to the active dataset. Use
   **New dataset** for each additional line. Drag a point to move it, right-click to delete,
   Shift+click to add a point on top of an existing one.
4. **Check & export.** Edit values in the live table, review the CSV preview and press
   **Download CSV** (or **Download for Excel (.xlsx)** to open the data in Excel).
5. **Keep your graphs.** Press **Store this graph**; reopen any stored graph from
   **Stored graphs**. Stored graphs last while the browser tab is open – use
   **Download library (.json)** to keep them and **Import a library file** next time.

**Canvas controls:** mouse wheel = zoom (once the canvas is active, or Ctrl+wheel anytime) ·
drag = pan · `+`/`−` zoom · `0` fit · `1` actual pixels · arrow keys pan · Ctrl+Z / Ctrl+Y
undo / redo · Delete removes the hovered point.

**Loupe (magnifier):** by default it stays in a fixed place – drag it by the **handle** on its
top edge anywhere on the canvas (the position is remembered) and **double-click** the handle to
send it back to the corner. The loupe never blocks the image: clicking on it places the point
at that spot of the image (shown magnified inside the loupe while you aim). In the canvas
toolbar, next to *Loupe*, you can switch it to *follows the cursor* instead.

---

## How the calibration works (rotation-safe, linear or log)

Each axis is mapped to *axis space*: `u = x` (linear) or `u = log10(x)` (log); same for `v`.
With the origin `O`, x-axis point `X₁` and y-axis point `Y₁` clicked at pixels `p₀, p₁, p₂`
and their typed values `(x₀, y₀)`, `x₁`, `y₁`:

```
[u, v]ᵀ = A · (p − p₀) + [u₀, v₀]ᵀ,   A = diag(u₁ − u₀, v₁ − v₀) · [p₁ − p₀ | p₂ − p₀]⁻¹
```

Because the axis directions come from the clicks, a rotated, mirrored or slightly skewed
scan is digitized correctly without straightening the image. All points are stored in
original-image pixels, so changing a value, an axis scale or a reference point instantly
updates every data value.

---

## Project structure

```
plot-digitizer/
├── app.py                    # the Streamlit page (single page)
├── requirements.txt          # dependencies for Streamlit Community Cloud
├── .streamlit/config.toml    # theme (linen + green), upload limit, viewer toolbar
├── assets/
│   ├── styles.css            # page styling (CSS)
│   ├── dark.css              # dark-mode styling (CSS)
│   └── favicon.png           # browser-tab icon
├── digitizer/
│   ├── calibration.py        # pixel ↔ data mapping, log axes, rotation, grid
│   ├── image_utils.py        # image loading (PNG/JPG/GIF/TIFF/BMP/WebP, colour/greyscale)
│   ├── state.py              # datasets, points, reference points + values, undo/redo
│   ├── library.py            # stored graphs, thumbnails, .json export/import
│   ├── export.py             # CSV in the required layout, and the same table as .xlsx
│   ├── canvas.py             # Python side of the interactive canvas component
│   ├── ui.py                 # HTML snippets for the page
│   └── frontend/
│       ├── index.html        # interactive canvas (HTML + embedded script)
│       └── style.css         # canvas styling
└── tests/                    # pytest suite (sample_graphs.py draws test graphs)
```

The interactive canvas is a Streamlit *custom component* written as a plain HTML page with
an embedded script (a browser can only report mouse clicks and wheel zoom through
JavaScript). It talks to Python with Streamlit's component messages, so there is no npm or
build step: the files are served as they are.

---

## Run locally

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Run the tests with `pip install pytest` and then `pytest`.

## Deploy on Streamlit Community Cloud

1. Push this folder to a **GitHub** repository, with `app.py`, `requirements.txt` and the
   `.streamlit` folder at the top level (not inside a sub-folder).
2. Go to [share.streamlit.io](https://share.streamlit.io), sign in with GitHub and choose
   **Create app → Deploy a public app from GitHub**.
3. Select the repository and the `main` branch, set **Main file path** to `app.py`, pick a
   short app URL, and under *Advanced settings* choose Python 3.12.
4. Click **Deploy**. The dependencies in `requirements.txt` are installed automatically;
   the app gets a public `*.streamlit.app` link. Every push to GitHub redeploys it.
5. Open the link in a private (incognito) window to check it works without signing in.
