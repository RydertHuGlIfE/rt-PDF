# rt-PDF-BETA

A fast, lightweight, native Linux PDF reader, inline text editor, annotator, and PDF toolkit built with **Python**, **PySide6**, **PyMuPDF**, **pypdf**, and **Pillow**.

`rt-PDF` uses a dark Material 3 Expressive theme with lavender accents and connected controls. Read, edit PDF text, annotate and use the PDF tools offline. The interface uses locally installed fonts and keeps the document’s original colors unless you enable dark pages.

---

## Key Features

### 1. Smooth Viewing & Navigation
- **Select and copy** — In the selection tool, double-click a word, triple-click a paragraph, or drag across text. Press `Ctrl+C` to copy. Paragraph boundaries follow the text blocks in the PDF. Drag on blank space to pan, or use the middle mouse button anywhere. Drag toward the top or bottom edge to scroll while selecting.
- **Find** — Press `Ctrl+F` to search the current PDF, including pending text edits. Use `Enter` and `Shift+Enter` to cycle through matches. Press `Esc` to dismiss the search bar. Both search and selection require a text layer.
- **Split view** — Click **Split view** to compare the two most recently viewed PDFs. If only one is open, choose a second file. Drag the divider to resize the panes. Each has independent navigation, search and editing. The lavender line marks the active pane for keyboard shortcuts. Click **Exit split** to return to the active tab.
- **Reopen closed tabs** — `Ctrl+Shift+T` restores the most recently closed tab. The app keeps up to 20 entries per session. PDFs reopen from disk with their page, zoom and reading modes. Discarded edits stay discarded. Tool tabs reopen with a fresh form.
- **60 FPS Smooth Scrolling:** Exponentially damped scrolling for both mouse wheel and high-precision touchpads (toggle with **Smooth** in the viewer header).
- **Precision Zoom:** `Ctrl + Scroll`, pinch-to-zoom native gestures, toolbar HUD zoom (`25%` – `500%`, lower if needed to fit two pages), and instant **Fit to Width** (`Ctrl+0`).
- **Floating Bottom HUD:** Compact floating pill over the bottom-center of the canvas for page jumping, previous/next page stepping, and zoom control.
- **Dark pages** inverts page colors, including images, in the viewer, thumbnails and presentation. Saved files keep their original colors.
- **Two pages** fits consecutive pages side by side. The arrows move one pair at a time. Click a page or its thumbnail to select it.
- **Present** (`F5`) shows one page at a time in fullscreen, including pending edits. Use the arrow keys, Space, mouse, or scroll wheel to navigate. Move the pointer to reveal controls. Press `Esc` or `F5` to return to the last page shown.
- **Organize pages** — Choose **PDF tools → Organize pages** on Home. For an open PDF, click **Organize** in the Pages sidebar or press `Ctrl+Shift+O`. Drag a thumbnail or use Earlier and Later to move it. Select several pages with Ctrl or Shift, or enter a range and click **Select**. Rotate the selected pages, remove them, or use **Keep only** to extract them. Reset restores the initial page layout. The numbers identify the original pages. The new PDF opens in its own tab and includes pending text edits and annotations.
- **Pages and Study** share one collapsible sidebar. Press `F4` to show or hide it and `F6` to open or close Study.
- **Large PDFs** open without extracting every page's text. The reader loads text on demand, renders thumbnails around the visible pages and keeps the caches bounded. Opening a PDF directly also skips building the Home screen.
- **Open PDF** (`Ctrl+O`) remembers the last folder and previews the selected PDF. Use Recent or a folder shortcut, type to filter names, or press `Ctrl+L` to paste a path. `Ctrl+H` shows hidden files. Use `Alt+Left`, `Alt+Right`, and `Alt+Up` to navigate.
- **Drag & Drop + CLI Support:** Drop any `.pdf` onto the window or launch directly via `python main.py path/to/file.pdf`.

### 2. Sejda-Style In-PDF Text Editing
- **Edit Existing PDF Text (`T`):** Hover over text in the PDF to highlight individual text spans, then click to edit text inline in-place.
- **Floating formatting bar** — Use the down and up arrows to change font size by 0.5 pt, or type a size from 6 to 120 pt. Bold reveals a weight slider. Italic, text color and delete apply to the whole text span. Click **Done** or press `Enter` to apply the edit.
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
- **Right-Docked Tool Rail:** Slim `64px` vertical rail featuring crisp HiDPI vector icons for:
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
- **Standard PDF annotations** include ink, rectangles, highlights and sticky notes. Study also reads highlights and comments created in other PDF viewers.

### Study sidebar

Press `F6` in a document or select **Study** beside **Pages**. Study takes the place of thumbnails, leaving vertical tabs and the annotation tools where they are. In narrow panes it floats over the document to keep the page at its current size. Press `F6` again to dismiss it.

- Press `Ctrl+D` to bookmark the current page or remove its bookmark. Bookmarks are stored locally by file path. The **Bookmarks** filter also shows the document's outline.
- Search by passage, comment or page number. Use the sliders next to search to filter highlights by color. Select a result to jump to its page or passage.
- Select a highlight and choose **Add note to highlight**, or use **Page note** for a sticky note. Press `Ctrl+Enter` to apply the note. Choose **Edit note** to change it or remove it.
- **Save** writes comments and sticky notes into the PDF, so anyone you share the file with can read them. Use **Save As** to keep a separate annotated copy. **Export & study → Revision notes** collects saved passages and notes into Markdown.

### 4. Home and PDF tools
- **Recent files** — Search by filename or look for the first-page preview. Click anywhere on a file row to open it. Hover over shortened names for the full filename. Use × to remove an entry or **Clear list** to clear recent files.
- **Vertical tabs:** Click the layout button at the top left to switch between horizontal and vertical tabs. Use **Expand** to show tab names and close buttons. **Collapse** returns to icons. Hovering leaves the width unchanged.

Press `Esc` or click **Back to PDF tools** to return to the tools list. Choosing the same tool again reopens its tab with your files, settings and results. Running jobs continue in the background. If a dropdown, file picker or overwrite prompt is open, `Esc` dismisses it first.

### Working with files

Choose a recent PDF, browse for a file, or drop files onto a tool. Preview the input, check the output count and edit the proposed filename before saving. Click the folder path to change the destination. By default the tool writes next to the first input. The tools work locally on saved files. Save any pending edits first when using a file from the reader. The organizer can include pending edits directly.

Batches default to **ZIP archive**. Pick **Separate files** to save each result individually. A single result saves directly. The app blocks overwriting the inputs, asks before replacing an existing single output, and stops a batch if any of its filenames would collide.

| PDF tool | What you can do |
| --- | --- |
| Organize pages | Drag pages into order, rotate groups, remove pages or keep just a selection. Save one organized copy. |
| Merge PDFs | Add PDFs in stages, drag to reorder, remove mistakes and save one PDF. |
| Split & extract | Split by parts, pick page ranges or save every page. Click the page strip to preview a page. Select **One PDF** to combine multiple ranges in the order entered. |
| Compress PDF | Choose Balanced, Strong, Lossless or a target size. If the original is already within the target or cannot be reduced, no extra copy is saved. |
| Export & study | Save images, copy selectable text, collect revision notes, or make lecture sheets. **A4 handout** fits the entire document onto fewer sheets with two or four pages per sheet. |
| Images to PDF | Arrange PNG, JPEG, BMP and WebP images into one PDF. |
| Page numbers & watermark | Set the first number, position and page range. Preview a text watermark alone or together with numbering. |
| PDF password | Protect a copy with AES-256 or remove password protection using the existing password. |

### Study workflows

- **Extract a chapter** in **Split & extract → Page ranges**. When a PDF has bookmarks for multiple chapters, pick one to append its pages. The picker uses the first bookmark level with distinct starts. Each chapter ends on the page before the next one. You can edit the ranges before saving.
- **Collect revision notes** in **Export & study → Revision notes**. Save your highlights first. Choose pages or leave the field blank for the whole PDF. Copy the notes or save a Markdown file with the original page numbers. This collects highlighted or underlined text, attached comments and sticky notes. Freehand strokes contain no selectable text, and image-only scans need OCR for text extraction.
- **Print lecture sheets** in **Export & study → Lecture sheets**. Choose two or three slides per A4 sheet and optionally enter a page range. Preview the sheets with the arrows. The PDF includes the original page numbers and ruled space beside each slide.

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
| `F4` | Show or hide the Pages and Study sidebar |
| `F5` | Start or exit fullscreen presentation |
| `F6` | Open or close Study |
| `Ctrl + D` | Add or remove a local bookmark |
| `Ctrl + Enter` *(in a note)* | Apply the note |
| `Ctrl + B` *(while editing text)* | Toggle bold for the active text span |
| `Shift` + `+` / `Shift` + `-` *(while editing text)* | Increase or decrease font size by 0.5 pt |
| `Ctrl + S` | Save edits & annotations to PDF |
| `Ctrl + Shift + S` | Save As |
| `Ctrl + Z` / `Ctrl + Y` | Undo / Redo |
| `Ctrl + +` / `Ctrl + -` | Zoom In / Zoom Out |
| `Ctrl + 0` | Fit to Width |
| `Enter` *(while editing text)* | Commit inline text edit |
| `Esc` *(while editing text)* | Cancel inline text edit |

---

## Linux installation

Use a Linux desktop with Bash, Python 3.10 or newer, venv, pip and fontconfig. Qt needs desktop libraries for your display server (X11/XCB or Wayland) and OpenGL. Availability of prebuilt Python packages depends on your distribution, architecture and Python version.

### Install from a GitHub release

Download the source archive and its matching SHA-256 file into one folder. Replace `v1.0.0` with the downloaded version.

```bash
sha256sum -c rt-PDF-v1.0.0.tar.gz.sha256
tar -xzf rt-PDF-v1.0.0.tar.gz
cd rt-PDF-v1.0.0
./install.sh
```

The installer downloads dependencies into a private Python environment and adds an **rt-PDF** application menu entry with PDF file support. It runs as your user without sudo. Open the app from the menu or run `~/.local/bin/rt-pdf "lecture notes.pdf"`. Run the installer again from a newer release to update.

The app and environment live in `$XDG_DATA_HOME/rt-pdf`, normally `~/.local/share/rt-pdf`. Choose a specific Python with `PYTHON=/path/to/python3 ./install.sh`. For an offline install using a Python environment that already has the dependencies in `requirements.txt`, run `./install.sh --use-python /path/to/python` and keep that environment available.

### Run from a checkout

```bash
git clone https://github.com/RydertHuGlIfE/rt-PDF.git
cd rt-PDF
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

### Logo and release builds

Put **logo.png** or **logo.ico** alongside `install.sh` in the repository root. PNG takes priority. If neither exists the built-in icon is used. Run `./logo.sh` to preview the 256 × 256 desktop icon at `dist/rt-pdf.png`. The installer runs this automatically. It preserves transparency and fits the image without stretching it.

Build the release on Linux with Bash, GNU tar, gzip and coreutils. The script packages the current application files, install scripts, selected logo, license, README and dependency list. Personal PDFs, virtual environments and caches stay out of the archive.

```bash
./release.sh v1.0.0
(cd dist && sha256sum -c rt-PDF-v1.0.0.tar.gz.sha256)
```

Upload the `.tar.gz` and `.sha256` files from `dist/` to a GitHub release. To publish directly, first commit and push the version you want to release, sign in with the GitHub CLI, then run `./release.sh v1.0.0 --publish`. This builds both files and creates the release targeting your current commit.
