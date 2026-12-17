# rt-PDF

**An offline PDF reader and editor for Linux.** Read a textbook beside your lab sheet, write a note on a highlighted passage, or turn a slide deck into a handout with room to write.

[Install on Linux](#install-on-linux) · [Study notes](#study-notes) · [Split view](#read-side-by-side) · [Text editing](#edit-pdf-text) · [PDF tools](#pdf-tools) · [Shortcuts](#keyboard-shortcuts)

![Lecture notes open in rt-PDF with highlighted definitions, matching comments in Study and the floating annotation wheel](docs/screenshots/reader.png)

## Install on Linux

rt-PDF is in beta. You’ll need a Linux desktop, Bash, Python 3.10 or newer, `venv`, `pip` and `fontconfig`. Qt also needs the desktop libraries for X11 or Wayland and OpenGL. To install from Git, run these commands.

```bash
git clone https://github.com/RydertHuGlIfE/rt-PDF.git
cd rt-PDF
./install.sh
```

The installer downloads the [Python dependencies](requirements.txt) into a private environment and adds **rt-PDF** to your applications menu. It runs as your user without `sudo`.

Open a **new terminal** and type `rt-pdf` in lowercase. You can also pass a PDF path.

```bash
rt-pdf
rt-pdf "lecture notes.pdf"
```

Each install or update sets up `~/.local/bin` in your user’s shell and login settings. The startup entries add it only when missing from `PATH`. Use `./install.sh --no-path` to leave those settings unchanged. The full command `~/.local/bin/rt-pdf` works immediately in the current terminal.

<details>
<summary>Already installed and seeing “command not found”?</summary>

From the checkout or extracted release folder, run `./install.sh --setup-path` and open a new terminal. This only sets up the existing launcher.

Bash, Zsh and Fish load the path from their startup files. Other shells can inherit it from a POSIX login profile or the systemd user environment after signing out and back in. If your shell resets its own `PATH`, include `$HOME/.local/bin` in that configuration.

</details>

<details>
<summary>Install from a release archive or update an existing installation</summary>

Download the versioned `.tar.gz` archive and its matching `.sha256` file from [GitHub Releases](https://github.com/RydertHuGlIfE/rt-PDF/releases) into the same folder. Substitute the version you downloaded for `v1.0.0`.

```bash
sha256sum -c rt-PDF-v1.0.0.tar.gz.sha256
tar -xzf rt-PDF-v1.0.0.tar.gz
cd rt-PDF-v1.0.0
./install.sh
```

Run the installer from a newer checkout or release to update. The default installation directory is `~/.local/share/rt-pdf`, or `$XDG_DATA_HOME/rt-pdf` if set.

Use `PYTHON=/path/to/python3 ./install.sh` to choose the interpreter. For an offline install with dependencies already available, use `./install.sh --use-python /path/to/python` and keep that environment available.

</details>

<details>
<summary>Try it from a checkout without installing a desktop launcher</summary>

From the repository root, run the following commands.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

Pass a PDF path after `main.py` to open it directly. With dependencies installed, run the test suite with `QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests`.

</details>

## Study notes

Press `Ctrl+O` or drop a PDF onto the window. To follow the example above, start with a definition you want to remember.

1. **Mark a passage.** Drag across the text and press `H`. Double-click to select a word or triple-click for a paragraph. With the highlighter active, dragging snaps to whole words across lines.
2. **Add a comment.** Press `F6` to open **Study**, select the highlight and choose **Add note to highlight**. Write your note and press `Ctrl+Enter`. Use **Page note** for a thought about the whole page.
3. **Find it again.** Search by passage, comment or page number. Filter highlights by color, then click a result to jump back to the passage.
4. **Export your notes.** Save the annotated PDF. Open a new tab with `Ctrl+T`, choose **PDF tools → Export & study**, and select the saved file. Set **Format** to **Revision notes**. Copy the notes or save them as Markdown.

The export keeps the original page numbers. Here’s an excerpt from the example above.

```markdown
## Page 1

> Amplitude is the distance from rest to a peak.

**Note** Measure from the center line.

> Frequency counts the cycles in one second.

**Note** Compare the two lab traces.
```

**What travels with the PDF?** Saving writes highlights, comments and sticky notes into the file. Anyone you share it with can read them. Bookmarks added with `Ctrl+D` stay on your computer, keyed to the file path. Study also shows the PDF’s outline and can read existing highlights and comments.

## Read side by side

Open two PDFs and click **Split view**. If only one is open, rt-PDF asks for a second file. Drag the divider to resize the panes. Click inside a pane to direct search, zoom, edits and keyboard shortcuts to that document.

![Split view with highlighted lecture notes on the left and a search for frequency in a lab guide on the right](docs/screenshots/split-view.png)

| Reading task | Control |
| --- | --- |
| Compare consecutive pages in one PDF | **Two pages** displays a spread and moves one pair at a time. |
| Read continuously without the toolbars | **Focus mode** (`F11`), also available in split view. Press `Esc` or `F11` to return at your current position. |
| Present slides | **Present** (`F5`) for one page at a time. Use the arrow keys, Space or the scroll wheel. |
| Read at night | **Dark pages** to invert the displayed pages and images. Saved colors stay unchanged. |
| Keep many tabs open | Use the top-left layout button for vertical tabs. **Expand** reveals names and close buttons. |

Toggle **Smooth** for mouse wheel and touchpad scrolling. Pinch or hold `Ctrl` while scrolling to zoom. Drag on blank space to pan, or use the middle mouse button anywhere on the page.

<details>
<summary>Opening files and reading large documents</summary>

Search **Recent files** by name or look for the cover thumbnail. Removing a recent entry leaves the file on disk. In **Open PDF**, preview the first page before opening, use `Ctrl+L` to paste a path or `Ctrl+H` to show hidden files.

For large documents, rt-PDF loads text on demand and renders thumbnails near the current view. Each viewer uses a 64 MiB page-image budget. Visible pages take priority and can exceed that budget at high zoom. Closing a tab releases its cached page images.

</details>

## Edit PDF text

Press `T` and click a line of text. Change the wording in place, adjust the size in half-point steps, or choose a color, bold weight or italic style. Formatting applies to the whole text span. Press `Enter` or click **Done** to apply the change, then save the PDF.

![Inline editing of the lecture title with half-point size controls, bold weight, italic, color, delete and Done](docs/screenshots/editing.png)

Use **Add Text** to place new text on a page. The editor samples the background and uses locally available fonts when it needs a substitute. Check the result before saving, especially if the original font is missing.

**Scanned PDFs** support drawing, freehand highlighting and new text. Editing, searching or selecting existing words requires a text layer. rt-PDF does not perform OCR.

### Draw and annotate

Use the right-hand toolbar or click **Radial** to switch to a movable wheel. Drag the wheel by its center or rim. Press `A` to change thickness, opacity and color. Hold `Shift` while dragging the highlighter to mark a diagram freehand.

| Adjust the active tool | Customize the wheel |
| --- | --- |
| ![Highlighter thickness, opacity and color controls beside the radial toolbar](docs/screenshots/radial.png) | ![Wheel editor with five tools enabled and a live preview of their clockwise order](docs/screenshots/wheel.png) |
| Click the active tool again to open its controls. | Right-click the center, drag tools into order and keep at least three checked. Click **Apply** to remember the layout. |

### Save and recover changes

Use **Save As** (`Ctrl+Shift+S`) to keep a separate annotated copy. Text edits and annotations share one undo history.

If rt-PDF closes with unsaved changes, it can reopen the draft in an editable tab on the next launch. Review it before saving. Recovery leaves the original PDF untouched.

<details>
<summary>Where drafts live and when they are removed</summary>

Drafts contain **unencrypted edit data**, including text, under `~/.config/rt-PDF/recovery` or `$XDG_CONFIG_HOME/rt-PDF/recovery`. While you type, the app checks for changes every 300 ms. A sudden exit can lose the latest keystrokes.

Saving, undoing all changes or explicitly discarding the edits clears the draft. If the source file is missing or its size or modification time changed, rt-PDF keeps the draft and skips automatic restoration.

</details>

### Print a PDF

Press `Ctrl+P` or click the printer icon beside **Focus mode**. In split view, click the pane you want to print first. Choose a printer or **Print to File (PDF)**. Expand **Options** to print the current page, a range or the whole document and set the number of copies.

Printing includes unsaved text edits, highlights and drawings in the document's original colors. **Dark pages** and search results stay on screen. Print to File produces a flattened copy. Use **Save As** to keep selectable text and editable annotations.

## PDF tools

Open **PDF tools** on Home to work with local files. Press `Esc` to return to the tools list. Reopening a tool brings back its current tab, including any job still running.

![Home showing all eight PDF tools, including merge, split, compress, export, conversion and password controls](docs/screenshots/tools.png)

### Organize pages

Press `Ctrl+Shift+O` in an open document. Drag thumbnails to reorder pages, or type `2-4, 7` and click **Select** to choose the four pages shown below. **Keep only** extracts that selection. **Save a copy** includes pending edits and annotations.

![Page organizer with original pages 2, 3, 4 and 7 selected for extraction from a ten-page document](docs/screenshots/organize.png)

### Print lecture sheets

Choose **Export & study → Lecture sheets**. Place two or three slides on each A4 sheet with ruled space beside them. The preview below turns nine slides into three sheets and preserves the slide numbers.

![Lecture sheets preview with three slides and lined writing space on each A4 page](docs/screenshots/lecture-sheets.png)

For a compact printout, **A4 handout** fits two or four pages per sheet. The same export tool can save PNG or JPEG images, copy selectable text and collect [revision notes](#study-notes).

### Other file tools

| Tool | What it does |
| --- | --- |
| **Merge PDFs** | Drag files into the order you want and save one combined PDF. |
| **Split & extract** | Split by parts, page ranges, chapters from the outline or individual pages. Choose **One PDF** to combine ranges in the order entered. |
| **Compress PDF** | Choose Balanced, Strong, Lossless or a target size. The tool skips unnecessary copies if the file already fits or cannot shrink further. |
| **Images to PDF** | Arrange PNG, JPEG, BMP and WebP images into one document. |
| **Page numbers & watermark** | Preview numbering, a text watermark or both on a chosen page range. |
| **PDF password** | Protect a copy with a password or unlock one using its existing password. |

**Save edits before running a file tool.** Apart from the organizer, the tools read the file on disk. Check the proposed filename and destination before saving. Batches default to a ZIP archive, with **Separate files** available if you prefer individual outputs.

## Customize the workspace

Open **Settings** with `Ctrl+,` or the gear at the top right. Pick an accent color, adjust window and floating-control transparency, change icon styles or turn off animations. **Layout** lets you move or hide the zoom controls and choose what opens in a new tab.

![Settings on the Home screen showing a teal accent, surface colors, page background and transparency sliders](docs/screenshots/settings.png)

## Keyboard shortcuts

| Action | Shortcut |
| --- | --- |
| Open a PDF | `Ctrl+O` |
| Print the active PDF | `Ctrl+P` |
| New tab / close tab / reopen closed tab | `Ctrl+T` / `Ctrl+W` / `Ctrl+Shift+T` |
| Switch to one of the first nine tabs | `Alt+1` through `Alt+9` |
| Find / next match / previous match | `Ctrl+F` / `Enter` / `Shift+Enter` |
| Zoom in or out / fit to width | `Ctrl` + `+` or `Ctrl` + `-` / `Ctrl+0` |
| Toggle the sidebar / Study | `F4` / `F6` |
| Toggle Focus mode / presentation | `F11` / `F5` |
| Bookmark the current page / apply a note | `Ctrl+D` / `Ctrl+Enter` |
| Copy selected text / highlight it | `Ctrl+C` / `H` |
| Edit text / toggle bold while editing | `T` / `Ctrl+B` |
| Increase or decrease text size by 0.5 pt | `Shift` + `+` or `Shift` + `-` |
| Pen / highlighter / eraser / rectangle | `P` / `H` / `E` / `R` |
| Toggle active tool controls | `A` |
| Undo / redo | `Ctrl+Z` / `Ctrl+Y` |
| Save / Save As | `Ctrl+S` / `Ctrl+Shift+S` |
| Organize pages / open settings | `Ctrl+Shift+O` / `Ctrl+,` |

`Esc` dismisses the current search, editor or fullscreen mode. In the regular reader it returns to selection and panning. You can reopen up to 20 recently closed tabs in the same session. PDFs reopen from disk at the previous page and zoom. Discarded edits stay discarded.

## License

rt-PDF is distributed under the [GNU General Public License v3.0](LICENSE).
