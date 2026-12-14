# rt-PDF-BETA

A fast, lightweight, native Linux PDF reader, inline text editor, annotator, and PDF toolkit built with **Python**, **PySide6**, **PyMuPDF**, **pypdf**, and **Pillow**.

Designed around a clean, dark, canvas-first interface inspired by **Drawboard PDF** and **Sejda**, `rt-PDF` lets you read smoothly, edit existing text directly inside PDFs, mark up documents with vector ink, and run everyday PDF utilities offline on your desktop.

---

## Key Features

### 1. Smooth Viewing & Navigation
- **Select and copy** — In the selection tool, double-click a word, triple-click a paragraph, or drag across text. Press `Ctrl+C` to copy. Paragraph boundaries follow the text blocks in the PDF. Drag on blank space to pan, or use the middle mouse button anywhere. Drag toward the top or bottom edge to scroll while selecting.
- **Find** — Press `Ctrl+F` to search the current PDF, including pending text edits. Use `Enter` and `Shift+Enter` to cycle through matches. Press `Esc` to dismiss the search bar. Both search and selection require a text layer.
- **Split view** — Click **Split view** to compare the two most recently viewed PDFs. If only one is open, choose a second file. Drag the divider to resize the panes. Each has independent navigation, search and editing. The blue line marks the active pane for keyboard shortcuts. Click **Exit split** to return to the active tab.
- **Reopen closed tabs** — `Ctrl+Shift+T` restores the most recently closed tab. The app keeps up to 20 entries per session. PDFs reopen from disk with their page, zoom and reading modes. Discarded edits stay discarded. Tool tabs reopen with a fresh form.
- **60 FPS Smooth Scrolling:** Exponentially damped scrolling for both mouse wheel and high-precision touchpads (toggle with **Smooth** in the viewer header).
- **Precision Zoom:** `Ctrl + Scroll`, pinch-to-zoom native gestures, toolbar HUD zoom (`25%` – `500%`, lower if needed to fit two pages), and instant **Fit to Width** (`Ctrl+0`).
- **Floating Bottom HUD:** Compact floating pill over the bottom-center of the canvas for page jumping, previous/next page stepping, and zoom control.
- **Dark pages** inverts page colors, including images, in the viewer, thumbnails and presentation. Saved files keep their original colors.
- **Two pages** fits consecutive pages side by side. The arrows move one pair at a time. Click a page or its thumbnail to select it.
- **Present** (`F5`) shows one page at a time in fullscreen, including pending edits. Use the arrow keys, Space, mouse, or scroll wheel to navigate. Move the pointer to reveal controls. Press `Esc` or `F5` to return to the last page shown.
- **Organize pages** — Choose **PDF tools → Organize pages** on Home. For an open PDF, click **Organize** in the Pages sidebar or press `Ctrl+Shift+O`. Drag a thumbnail or use Earlier and Later to move it. Rotate, remove, or reset pages before saving a separate copy. The numbers identify the original pages. The new PDF opens in its own tab and includes pending text edits and annotations.
- **Page Thumbnail Sidebar:** Collapsible (`F4`) live-rendered thumbnail strip synchronized with the active scroll position.
- **Open PDF** (`Ctrl+O`) remembers the last folder and previews the selected PDF. Use Recent or a folder shortcut, type to filter names, or press `Ctrl+L` to paste a path. `Ctrl+H` shows hidden files. Use `Alt+Left`, `Alt+Right`, and `Alt+Up` to navigate.
- **Drag & Drop + CLI Support:** Drop any `.pdf` onto the window or launch directly via `python main.py path/to/file.pdf`.

### 2. Sejda-Style In-PDF Text Editing
- **Edit Existing PDF Text (`T`):** Hover over text in the PDF to highlight individual text spans, then click to edit text inline in-place.
- **Floating Formatting Mini-Bar:** Adjust **font size (`pt`)**, **Bold**, **Italic**, **Text Color**, or **Delete (`Del`)** an entire span directly over the page.
- **Add New Text:** Click anywhere on any page with the **Add Text** tool to insert new text.
- **Smart Background Blending:** Automatically samples surrounding page pixels so live previews and edits blend cleanly over white or tinted backgrounds without opaque artifacts.
- **Linux Font Matching:** Uses `fontconfig` (`fc-match`) + Qt font registration with PDF Base-14 fallbacks so the inline editor and the saved PDF match closely.
- **Non-Destructive Preview & Clean Commit:** All text edits preview live in memory with full Undo/Redo support and are permanently applied on **Save** (`Ctrl+S`) using transparent redaction (preserving underlying images and vector graphics).

### Automatic recovery

rt-PDF keeps a private local draft for each PDF with unsaved edits. It records completed text changes and annotations, and checks for changes while typing every 300 ms. The most recent keystrokes can be lost if the app stops before the next update.

On launch, rt-PDF restores drafts from a crash or a previous quit into editable tabs. Review the changes, then use **Save** or **Save As**. Saving, undoing all changes, or explicitly discarding a tab clears its draft. Recovery never overwrites the original PDF.

Drafts contain unencrypted edit data, including text, under `$XDG_CONFIG_HOME/rt-PDF/recovery` (normally `~/.config/rt-PDF/recovery`). If the original is missing or its size or modification time has changed, rt-PDF keeps the draft and skips automatic restoration.

### 3. Annotation workspace
- **Radial** in the viewer header switches between the right rail and a floating wheel. Click a selected drawing tool again, use the settings button, or press `A` to open its controls beside the active palette. Drag the wheel by its center or rim. New documents remember the last layout.
- **Customize the wheel** — Right-click the wheel center, or click its sliders and choose **Customize wheel**. Drag tools into clockwise order and uncheck tools to hide them. Keep at least three visible. Apply saves the layout across tabs and launches. Reset restores the default order in the preview.
- **Smart highlights** — Press `H` on a selection to mark that exact range. With the highlighter active, click a word or drag over text to highlight whole words across lines. Start on blank space or hold `Shift` while dragging to draw freehand. Use freehand on image-only scans.
- **Right-Docked Tool Rail:** Slim `54px` vertical rail featuring crisp HiDPI vector icons for:
  - **Pan / Scroll** (`Esc`)
  - **Edit PDF Text** (`T`)
  - **Add Text**
  - **Pen** (`P`)
  - **Highlighter** (`H` — multiply blend mode for readable highlights)
  - **Eraser** (`E` — click or drag across strokes/shapes to remove)
  - **Rectangle** (`R`)
- **Quick Favorite Presets:** One-click favorite dots on the rail (Red Fine Pen, Blue Pen, Yellow Highlighter) for instant tool switching.
- **Floating Properties Popover (`A` or `•••`):** Configure stroke thickness (`1–24 pt`), opacity (`10–100%`), an 8-color swatch grid, or any custom color.
- **Unified Undo / Redo (`Ctrl+Z` / `Ctrl+Y`):** A single history stack tracks both text edits and ink/shape annotations in chronological order.
- **Standard PDF Annotations:** Loads and saves native `INK`, `SQUARE` and rt-PDF `HIGHLIGHT` annotations so markups remain compatible with other PDF viewers.

### 4. Home and PDF tools
- **Recent files** — Search by filename or look for the first-page preview. Click anywhere on a file row to open it. Hover over shortened names for the full filename. Use × to remove an entry or **Clear list** to clear recent files.
- **Vertical tabs:** Click the layout button at the top left to switch between horizontal and vertical tabs.

Press `Esc` or click **Back to PDF tools** to return to the tools list. The tool tab keeps its files, settings and results, and running jobs continue. If a dropdown, file picker or overwrite prompt is open, `Esc` dismisses it first.

**10 offline PDF tools**
  1. **Merge PDFs** — Combine multiple PDFs into a single document.
  2. **Split PDF** — Visual split preview bar supporting split at a specific page, multiple cut points, divide evenly, custom page ranges (e.g. `1-10, 11-29`), or burst every page into individual PDFs.
  3. **Compress PDF** — Choose Lossless, Balanced, Strong, or a target size. Lossless packs objects, removes duplicates, and compresses streams and embedded fonts. Balanced and Strong also recompress photos, including smaller images embedded in slides, and reduce oversized scans. Target mode tries progressively smaller scans and reports the actual size. All modes keep the smallest candidate, including the original.
  4. **Extract / Delete Pages** — Extract selected page ranges into a new PDF or strip unwanted pages.
  5. **Rotate Pages** — Rotate all or specific page ranges by `90° CW`, `180°`, or `90° CCW`.
  6. **PDF to Images** — Export all or selected pages to **PNG** or **JPEG** at `96`, `150`, or `300 DPI`.
  7. **Images to PDF** — Convert `PNG`, `JPG`, `JPEG`, `BMP`, and `WebP` images into a PDF.
  8. **Protect / Unlock PDF** — Encrypt PDFs with **AES-256** password protection or remove an existing password.
  9. **Lecture handout** — Arrange two or four source pages per printable A4 sheet.
  10. **Export study text** — Save selectable text from a page range to a UTF-8 file with page labels. Image-only scans require OCR first.

---

## Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Esc` *(in a PDF)* | Switch to Pan / Scroll tool |
| `Esc` *(in a tool)* | Go back one step toward the PDF tools list |
| `T` | Edit PDF Text tool |
| `P` | Pen tool |
| `H` | Highlight selected text or activate the highlighter |
| `Shift` + drag with the highlighter | Draw a freehand highlight |
| `E` | Eraser tool |
| `R` | Rectangle tool |
| `A` | Toggle Stroke / Color Properties Popover |
| `Ctrl + O` | Browse and preview PDFs |
| `Ctrl + Shift + O` | Organize pages in a copy |
| `Ctrl + T` / `Ctrl + W` | Open or close a workspace tab |
| `Ctrl + Shift + T` | Reopen the last closed tab |
| `Ctrl + F` | Find text in the active PDF |
| `Enter` / `Shift + Enter` *(in Find)* | Next or previous match |
| `Ctrl + C` | Copy selected text |
| `Alt + 1…9` | Switch to a tab |
| `F4` | Toggle Page Thumbnail Sidebar |
| `F5` | Start or exit fullscreen presentation |
| `Ctrl + B` *(while editing text)* | Toggle bold for the active text span |
| `Ctrl + S` | Save edits & annotations to PDF |
| `Ctrl + Shift + S` | Save As |
| `Ctrl + Z` / `Ctrl + Y` | Undo / Redo |
| `Ctrl + +` / `Ctrl + -` | Zoom In / Zoom Out |
| `Ctrl + 0` | Fit to Width |
| `Enter` *(while editing text)* | Commit inline text edit |
| `Esc` *(while editing text)* | Cancel inline text edit |

---

## Installation

### Prerequisites
- **Python 3.10+** (recommended)
- **Linux** with `fontconfig` (`fc-match`) installed (standard on virtually all Linux desktop distributions)

### Setup
```bash
git clone https://github.com/<your-username>/rt-PDF.git
cd rt-PDF

python -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
python main.py
```
