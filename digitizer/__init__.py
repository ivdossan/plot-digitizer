"""Core package for the Plot Digitizer Streamlit app (NE 111 term project).

Modules
-------
calibration   pixel <-> data mapping for linear / log axes (rotation-safe)
image_utils   loading PNG/JPG/GIF/TIFF/BMP/WebP images, colour or greyscale
state         datasets, points, reference points + values, undo/redo history
library       stored graphs (thumbnails, export / import as a .json file)
export        CSV export in the required two-header-row layout
canvas        Python wrapper for the interactive HTML canvas component
ui            HTML snippets used by the page
"""

__version__ = "1.1.0"
