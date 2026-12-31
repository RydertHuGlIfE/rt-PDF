<h1 align="center">rt-PDF</h1>

<p align="center">
  <strong>An offline PDF reader and editor for Linux and Windows</strong><br>
  Compare papers side by side, turn highlights into revision notes and print slides with room to write.
</p>

<p align="center">
  <a href="#install-on-linux"><img alt="Linux beta" src="https://img.shields.io/badge/Linux-beta-cfb4ff?logo=linux&amp;logoColor=white&amp;labelColor=302a3c"></a>
  <a href="#install-on-windows"><img alt="Windows x64 preview" src="https://img.shields.io/badge/Windows_x64-preview-cfb4ff?labelColor=302a3c"></a>
  <a href="https://github.com/RydertHuGlIfE/rt-PDF/releases"><img alt="Total GitHub release downloads" src="https://img.shields.io/github/downloads/RydertHuGlIfE/rt-PDF/total.svg?labelColor=302a3c&amp;color=cfb4ff"></a>
  <a href="LICENSE"><img alt="GNU General Public License v3.0" src="https://img.shields.io/badge/license-GPLv3-cfb4ff?labelColor=302a3c"></a>
</p>

<p align="center">
  <a href="#install-on-linux"><img src="docs/nav/install.svg" alt="Install on Linux"></a>
  <a href="#install-on-windows"><img src="docs/nav/windows.svg" alt="Install on Windows"></a>
</p>

<p align="center">
  <a href="#study-notes"><img src="docs/nav/study.svg" alt="Study notes"></a>
  <a href="#read-side-by-side"><img src="docs/nav/split.svg" alt="Split view"></a>
  <a href="#edit-pdf-text"><img src="docs/nav/edit.svg" alt="Editing"></a>
  <a href="#pdf-tools"><img src="docs/nav/tools.svg" alt="PDF tools"></a>
  <a href="#keyboard-shortcuts"><img src="docs/nav/shortcuts.svg" alt="Shortcuts"></a>
</p>

![A physics handout in rt-PDF with two highlighted definitions, their comments in Study and the floating tool wheel](docs/screenshots/reader.png)

## Study notes

Found a definition you'll need for the exam? Highlight it once, add a reminder and export both with the original page number.

1. **Highlight a passage.** Drag to select text and press `H`. Double-click for a word or triple-click for a paragraph. The highlighter snaps to words across lines.
2. **Add a comment.** Press `F6`, select the highlight in **Study** and choose **Add note to highlight**. Press `Ctrl+Enter` to keep it. Use **Page note** for a thought about the whole page.
3. **Find it again.** Search by passage, comment or page number. Filter by color and click a result to jump straight to the passage.
4. **Export your notes.** Save the PDF, then open **PDF tools → Export & study** in a new tab. Choose the saved PDF and set **Format** to **Revision notes**. Copy the text or save it as Markdown.

<details>
<summary>See the Markdown export from the handout above</summary>

```markdown
## Page 1

> Amplitude is the distance from rest to a peak.

**Note** Measure from the center line.

> Frequency counts the cycles in one second.

**Note** Compare the two lab traces.
```

</details>

**Sharing a PDF?** Saved highlights, comments and sticky notes travel with the file. Bookmarks you add with `Ctrl+D` stay on your computer.

## Read side by side

Open a textbook, click **Split view** and choose your lab guide. Drag the divider to give either document more room. Click inside a pane to search, zoom, edit or print that PDF.

![Searching for frequency in a lab guide while keeping the highlighted definition visible in the left pane](docs/screenshots/split-view.png)

| When you want to… | Use |
| --- | --- |
| See facing pages in a single PDF | **Two pages** to move one spread at a time |
| Hide the toolbars | **Focus mode** (`F11`), including in split view |
| Present a slide deck | **Present** (`F5`), then the arrow keys, Space or the scroll wheel |
| Read at night | **Dark pages** to invert screen colors while keeping saved and printed colors intact |
| Keep several papers open | **Vertical tabs** and **Expand** to see filenames |

### Play embedded audio

Click a speaker on the page or press `Ctrl+Shift+A` to browse recordings in the active PDF. Select a track, press **Play** and drag the slider to seek. Switching documents stops playback.

The player supports standard PDF sound annotations and embedded audio files such as WAV, MP3, Ogg and FLAC. Playback depends on the codecs available to Qt. External links, scripts and multimedia presentations are outside the player's scope.

<details>
<summary>Finding files and navigating large documents</summary>

Press `Ctrl+O` or drop a PDF onto the window. **Open PDF** previews the first page. Use `Ctrl+L` to paste a path or `Ctrl+H` to show hidden files. Removing a file from **Recent files** leaves it on disk.

Pinch or hold `Ctrl` while scrolling to zoom. Drag on blank space to pan or use the middle mouse button anywhere on the page. Toggle **Smooth** for wheel and touchpad scrolling.

rt-PDF loads text on demand and renders nearby thumbnails. Each viewer budgets 64 MiB for cached page images. Visible pages can exceed that budget at high zoom. Closing a tab releases its page cache.

</details>

## Edit PDF text

Press `T` and click a line to edit it in place. Adjust the size in half-point steps, change the color or use `Ctrl+B` for bold. Formatting applies to the whole text span. Press `Enter` to apply or `Esc` to cancel.

To move existing or added text, drag the **four-way arrow** at the left of the formatting bar. Use `Alt` + an arrow key to nudge the text one PDF point at a time. You can reposition text anywhere on the same page.

![Editing a lecture title in place with controls for size, bold weight, italic and color](docs/screenshots/editing.png)

Use **Add Text** to write anywhere on a page. If a font is missing, rt-PDF uses a local substitute. Check the result before saving.

**Scanned pages** support drawing, freehand highlights and new text. Selecting, searching or editing existing words requires a text layer. rt-PDF does not perform OCR.

### Draw and annotate

Use the toolbar on the right or choose **Radial** for a movable wheel. Drag its center or rim to reposition it. Hold `Shift` while highlighting to mark a diagram freehand.

| Adjust a tool | Customize the wheel |
| --- | --- |
| ![Highlighter controls for thickness, opacity and color](docs/screenshots/radial.png) | ![Wheel editor showing five tools and a live preview of their order](docs/screenshots/wheel.png) |
| Press `A` or click the active tool again to adjust thickness, opacity and color. | Right-click the center, drag tools into order and click **Apply**. Keep at least three tools enabled. |

### Save and recover changes

Text edits and annotations share one undo history. Use **Save As** (`Ctrl+Shift+S`) to keep a separate annotated copy. After an unexpected exit, rt-PDF can reopen your draft in an editable tab. The original stays untouched until you save.

On Windows, another app can lock the PDF while you edit it. If saving fails, close the file in the other app and try again. You can also use **Save As** to keep your edits in a new file.

<details>
<summary>Where recovery drafts live and when they are removed</summary>

Drafts contain **unencrypted edit data**, including text. The app checks for changes every 300 ms while you type. A sudden exit can lose the latest keystrokes.

| Platform | Recovery folder |
| --- | --- |
| Windows | `%LOCALAPPDATA%\rt-PDF\recovery` |
| Linux | `~/.config/rt-PDF/recovery` or `$XDG_CONFIG_HOME/rt-PDF/recovery` |

Saving, undoing all changes or explicitly discarding edits clears the draft. If the original file is missing or its size or modification time has changed, rt-PDF keeps the draft and skips automatic restoration.

</details>

### Digitally sign a PDF

Click **Sign** beside the printer or press `Ctrl+Shift+D`. Choose a PKCS#12 identity (`.p12` or `.pfx`) containing your certificate and private key. Enter its password if needed.

Pick an empty signature field, place a visible stamp on the current page by clicking the preview, or choose **Invisible signature**. Add an optional reason, then click **Sign and save copy**. The signed PDF opens in a new tab. Its public certificate identifies the signer. Your private key and password stay local.

The first signature includes your pending edits. To add a signature to an already signed PDF, leave the content unchanged. Editing or flattening a signed PDF can invalidate earlier signatures. A recipient's PDF viewer determines whether it trusts your certificate.

### Print a PDF

Press `Ctrl+P` or click the printer beside **Focus mode**. Choose a printer or **Print to File (PDF)**. Use the arrows below the preview to check each sheet.

| Print range | What prints |
| --- | --- |
| **All pages** | The whole PDF in the active pane |
| **Current page** | The full current page, regardless of zoom |
| **Current view** | Only the visible PDF content, including any adjacent pages in the same view |
| **Selected pages** | Page numbers and ranges such as `1, 3-5, 8`. Overlapping ranges print each page once. |

Set the paper size, orientation and copies under **General**. For custom paper, enter width and height in millimeters, inches or points. **Advanced** controls color, pages per sheet, page order and margins. Two-sided printing appears for supported printers. For four or more pages per sheet, choose whether to fill rows or columns first.

Unsaved text edits, highlights and drawings appear in the printout. Search results stay on screen. **Print to File** creates a flattened copy. Choose **Save As** to keep selectable text and editable annotations.

## PDF tools

Open **PDF tools** on Home. Press `Esc` to return to the list. Reopening a tool brings back its tab and any job still running.

| Organize pages | Print lecture sheets |
| --- | --- |
| ![Page organizer with pages 2, 3, 4 and 7 selected for extraction](docs/screenshots/organize.png) | ![Three slides on an A4 page with ruled space for handwritten notes](docs/screenshots/lecture-sheets.png) |
| Press `Ctrl+Shift+O` in a PDF. Drag thumbnails to reorder pages or select `2-4, 7` and choose **Keep only** to extract them. | Choose **Export & study → Lecture sheets** for two or three slides per A4 page with writing space. **A4 handout** fits two or four pages per sheet. |

**Save your edits before using a file tool.** The organizer includes pending edits when you choose **Save a copy**. The other tools read the file on disk.

<details>
<summary>Browse all file tools</summary>

![The PDF tools tab on Home with options for merging, splitting, exporting and protecting documents](docs/screenshots/tools.png)

| Tool | What you can do |
| --- | --- |
| **Merge PDFs** | Drag files into order and save one combined document. |
| **Split & extract** | Split by chapter, range or individual page. Choose **One PDF** to combine ranges in the order entered. |
| **Compress PDF** | Set an upload limit or choose Balanced, Strong or Lossless compression. |
| **Export & study** | Save page images, copy text, collect [revision notes](#study-notes) or make handouts. |
| **Images to PDF** | Arrange PNG, JPEG, BMP and WebP images into one PDF. |
| **Page numbers & watermark** | Preview numbering, a text watermark or both on selected pages. |
| **PDF password** | Protect a copy or unlock a PDF with its existing password. |

Check the proposed filename and destination before saving. Batches default to a ZIP archive. Choose **Separate files** for individual outputs.

</details>

## Customize the workspace

Open **Settings** with `Ctrl+,` or the gear at the top right. Choose an accent color and icon style, adjust transparency or turn off animations. In **Layout**, move or hide the zoom controls and choose what opens in a new tab.

Turn on **Settings → Layout → Remember last page** to reopen each PDF where you left off. This is off by default. Closing a tab or quitting rt-PDF saves the page number locally for that file path.

![Settings on Home with a teal accent, surface colors, page background and transparency controls](docs/screenshots/settings.png)

## Keyboard shortcuts

| Reading | Shortcut | Editing | Shortcut |
| --- | --- | --- | --- |
| Open a PDF | `Ctrl+O` | Edit text | `T` |
| Find text | `Ctrl+F` | Toggle bold while editing | `Ctrl+B` |
| Next or previous match | `Enter` / `Shift+Enter` | Change size by 0.5 pt | `Shift` + `+` / `Shift` + `-` |
| Pages or Study | `F4` / `F6` | Copy or highlight a selection | `Ctrl+C` / `H` |
| Focus or present | `F11` / `F5` | Pen or highlighter | `P` / `H` |
| Bookmark a page | `Ctrl+D` | Eraser or rectangle | `E` / `R` |
| Zoom in or out | `Ctrl` + `+` / `Ctrl` + `-` | Tool controls | `A` |
| Fit width | `Ctrl+0` | Apply a note | `Ctrl+Enter` |
| Print the active PDF | `Ctrl+P` | Undo or redo | `Ctrl+Z` / `Ctrl+Y` |
| Embedded audio | `Ctrl+Shift+A` | Sign a copy | `Ctrl+Shift+D` |

<details>
<summary>Tabs, saving and workspace shortcuts</summary>

| Action | Shortcut |
| --- | --- |
| New tab / close tab / reopen closed tab | `Ctrl+T` / `Ctrl+W` / `Ctrl+Shift+T` |
| Switch to one of the first nine tabs | `Alt+1` through `Alt+9` |
| Save / Save As | `Ctrl+S` / `Ctrl+Shift+S` |
| Organize pages / open settings | `Ctrl+Shift+O` / `Ctrl+,` |

`Esc` dismisses the current search, editor or fullscreen mode. In the reader it returns to selection and panning. Reopen up to 20 recently closed tabs per session. PDFs reopen from disk at the previous page and zoom. Discarded edits stay discarded.

</details>

<details>
<summary>Project structure</summary>

Start the reader with `python3 main.py` or `python3 -m rt_pdf` from the repository root. Both use `rt_pdf/app.py` to open the main window.

| Directory | Contents |
| --- | --- |
| `rt_pdf/reader/` | PDF rendering, document tabs, navigation, search, study, presentation and audio |
| `rt_pdf/editing/` | Text editing, annotations, recovery and digital signatures |
| `rt_pdf/tools/` | PDF operations, page organizer and background worker |
| `rt_pdf/printing/` | Print dialog and page layout |
| `rt_pdf/ui/` | Home, file picker, workspace, settings, themes and shared widgets |
| `assets/logo/` | App icons and artwork |
| `examples/` | Sample PDF with embedded audio |
| `tests/` | Reader, tools and Linux packaging tests |
| `packaging/windows/` | Windows launcher, setup wizard, build dependencies and smoke test |
| `docs/` | README screenshots and navigation graphics |

Both installers use [packaging/modules.txt](packaging/modules.txt). Add new application modules there so they ship with the reader. Run `./release.sh v1.2.3` to build a Linux archive and checksum in `dist/`.

</details>

## Install on Windows

The Windows preview supports **Windows 10 and 11 on x64**. The installer includes Python and Qt and works offline. It installs for your account without administrator access.

1. Look for `rt-PDF-Setup.exe` and its matching `.sha256` file in [GitHub Releases](https://github.com/RydertHuGlIfE/rt-PDF/releases). If no Windows build is available, see the build instructions below.
2. Run `rt-PDF-Setup.exe`. The preview is unsigned, so Windows may show an unknown publisher warning.
3. Choose whether to add a desktop shortcut. On **Choose Install Location**, keep the default or select **Browse** to pick a writable folder, then select **Install**.
4. Launch **rt-PDF** from the Start menu, or right-click a PDF in File Explorer and choose **Open with → rt-PDF**. Setup leaves your default PDF reader unchanged.

To update, close rt-PDF and run the new installer in the same folder. To move the app, uninstall it first. Open **Uninstall rt-PDF** from the Start menu, select **rt-PDF** under **Settings → Apps**, or run `Uninstall.exe` in the installation folder.

<details>
<summary>Build the Windows installer on Linux</summary>

From a repository checkout, use Python 3.10+, [uv](https://docs.astral.sh/uv/) and NSIS 3 (`makensis`). On x64 Linux with `bsdtar`, the script can fetch NSIS automatically. The first build needs internet access. The finished installer works offline.

```bash
./installer_windows.sh
```

The script writes `dist/rt-PDF-Setup.exe` and verifies `dist/rt-PDF-Setup.exe.sha256`. To set the version shown in Windows, run `./installer_windows.sh 0.6.2` with your version number.

To build on GitHub, open **Actions → Windows installer → Run workflow** and enter the version. After the Windows test passes, download **rt-PDF-Windows-x64** from the run's artifacts. The workflow leaves publishing up to you.

</details>

## Install on Linux

rt-PDF is in beta. You'll need a Linux desktop, Bash, Git, Python 3.10 or newer, `venv`, `pip` and `fontconfig`. Qt uses the desktop libraries for X11 or Wayland and OpenGL.

```bash
git clone https://github.com/RydertHuGlIfE/rt-PDF.git
cd rt-PDF
./install.sh
```

The installer creates a private Python environment for the [dependencies](requirements.txt) and adds **rt-PDF** to your applications menu. It runs as your user without `sudo`.

Open a **new terminal** and launch the reader with either command.

```bash
rt-pdf
rt-pdf "lecture notes.pdf"
```

<details>
<summary>Install from a release archive</summary>

Download the versioned `.tar.gz` archive and its matching `.sha256` file from [GitHub Releases](https://github.com/RydertHuGlIfE/rt-PDF/releases) into the same folder. Replace `v1.0.0` with the version you downloaded. Check the archive before extracting it.

```bash
version=v1.0.0
archive="rt-PDF-${version}.tar.gz"
sha256sum -c "$archive.sha256" &&
  tar -xzf "$archive" &&
  cd "rt-PDF-${version}" &&
  ./install.sh
```

</details>

<details>
<summary>Update rt-PDF or choose a Python environment</summary>

Run `./install.sh` from the updated checkout or a newer unpacked release. The default install directory is `~/.local/share/rt-pdf`, or `$XDG_DATA_HOME/rt-pdf` if set.

Use `PYTHON=/path/to/python3 ./install.sh` to choose an interpreter. For an offline install with dependencies already available, use `./install.sh --use-python /path/to/python` and keep that environment available.

</details>

<details>
<summary>Fix “rt-pdf: command not found” or opt out of PATH changes</summary>

Run `~/.local/bin/rt-pdf` to start immediately. To repair the launcher path, run `./install.sh --setup-path` from the checkout or extracted release folder and open a new terminal.

The installer adds `~/.local/bin` to your shell and login settings when needed. Bash, Zsh and Fish read their startup files. Other shells can inherit the path after you sign out and back in. If your shell resets `PATH`, include `$HOME/.local/bin` in that configuration.

Use `./install.sh --no-path` to leave shell and login settings unchanged.

</details>

<details>
<summary>Run from source without installing a launcher</summary>

From the project directory, run these commands.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

Pass a PDF path after `main.py` to open it directly. Run the tests with `QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests`.

</details>
