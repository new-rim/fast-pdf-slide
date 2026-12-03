# fast-pdf-slide

**Turn an HTML slide deck into a PDF that looks exactly like the screen, with links that still click and text you can still search.**

[한국어](README.md) · English

![Claude Code skill](https://img.shields.io/badge/Claude%20Code-skill-6B5B95?style=flat-square)
![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](LICENSE)

![The same sample deck converted with browser print and with fast-pdf-slide](docs/demo.png)

## Why

Printing an HTML deck (Cmd+P or `page.pdf()`) hands it to the browser's print engine, which lays the page out again. Hand-made decks often come out broken: slides get cut, dark backgrounds turn white, mockup shadows turn into dark boxes, and elements that fade in stay invisible.

Screenshot-based exporters fix the look, but the PDF becomes a stack of pictures. Links stop working, and nothing can be searched or copied.

**fast-pdf-slide does both.** It captures every slide exactly as the browser shows it. Then it puts back:

- **clickable links** in the same places, and
- **an invisible text layer**, so Cmd+F and copy-paste work.

## Features

- **Same as the screen.** Each slide is captured at its real size (2× retina) after fonts, images, videos and entrance animations have finished.
- **Links that still click.** External URLs, `mailto:` and `tel:` stay links. In-deck jumps (`#id`, `#3`) become links to the right PDF page. A wrapped text link gets one link per line. A link around a card covers the whole card.
- **Searchable and copyable.** The visible text sits behind the image as an invisible layer, line by line. Only the glyphs actually used are embedded, which added about 0.1 MB on a 33-slide deck.
- **Works with hand-made decks.**
  - Finds slides automatically (`.slide`, `[data-slide]`, `.reveal .slides > section`, …).
  - Moves through them with the deck's own navigation (→ key, `#n`).
  - If that fails, it forces each slide visible and warns you.
- **No UI in the shots.** Elements floating outside the slides (nav buttons, progress bars, toolbars, notes panels) are hidden automatically.
- **Checks its own output.** It re-opens the PDF and compares page, link and character counts with what it expected.
- **Leaves only the PDF.**
  - Captures stay in memory.
  - It never overwrites an existing PDF (it writes `_2`, `_3` instead).
  - It skips local `file://` links by default, because they would show your folder path and won't open for anyone else.

## Installation

### Claude Code

```bash
git clone https://github.com/new-rim/fast-pdf-slide.git ~/.claude/skills/fast-pdf-slide
pip install -r ~/.claude/skills/fast-pdf-slide/requirements.txt
```

The skill uses your installed Google Chrome. If you don't have it, run `python3 -m playwright install chromium`.

Then type `/fast-pdf-slide path/to/deck.html` in Claude Code, or just ask for it in plain words.

### Other agents, or no agent

It is a plain Python CLI. Point your agent at `SKILL.md`, or run the scripts yourself (see below).

## Usage

### In Claude Code

> "Make a PDF of ~/decks/pitch.html"
>
> "Export this deck to PDF and keep it under 10 MB"

Claude then:

1. runs the conversion,
2. checks a contact sheet of every page (links boxed in red, text in blue),
3. deletes the check images, and
4. reports pages, links, searchable characters and any warnings.

### From the terminal

```bash
# 1. Convert (writes deck.pdf next to deck.html)
python3 scripts/slides_to_pdf.py deck.html

# 2. Check: links per page, a phrase search, and a contact sheet in a temp folder
python3 scripts/inspect_pdf.py deck.pdf --find "Q3 revenue" --text-boxes

# 3. Clean up the check images
python3 scripts/inspect_pdf.py --clean
```

Speed is about one second per slide. In testing, a 33-slide 1920×1080 deck took about 30 seconds and produced a 14.5 MB PDF.

## Options

| Option | Default | What it does |
|---|---|---|
| `-o, --out` | `<name>.pdf` | Output path (overwrites if given) |
| `--selector` | auto | CSS selector for slides |
| `--size WxH` | auto | Slide size (most common slide size → `@page` size → 1920×1080) |
| `--scale` | 2 | Capture scale (2 = retina) |
| `--format` | jpeg | `jpeg` or `png` (png is 3–5× larger) |
| `--quality` | 90 | JPEG quality. Use `--scale 1.5 --quality 80` to meet upload limits |
| `--wait` | 400 | Extra wait per slide in ms (raise it if slides are caught mid-animation) |
| `--mode` | auto | `nav` (stacked slides), `scroll` (slides one under another), `force` |
| `--hide` | — | Extra CSS selectors to hide |
| `--no-text` | off | Skip the text layer (pure image PDF) |
| `--keep-file-links` | off | Keep `file://` links |
| `--keep-images DIR` | — | Also save each capture and a `links.json` |

## How it works

1. Opens the deck in headless Chrome with the viewport set to the slide size, so the deck's auto-fit scale is exactly 1.
2. Brings each slide on screen with the deck's own navigation, then waits for fonts, images, videos and animations.
3. Hides fixed or sticky elements that sit outside the slides, then screenshots only the slide.
4. Measures every visible `<a href>` and every line of visible text, as positions relative to the slide.
5. Builds the PDF with PyMuPDF:
   - one image per page (page size = slide px × 0.75 pt),
   - link annotations on top,
   - invisible text (render mode 3) set in a subset CJK-capable font.
6. Re-opens the PDF and verifies page, link and character counts.

## How it compares

| | fast-pdf-slide | Browser print / print-based exporters | Typical screenshot exporters |
|---|---|---|---|
| Looks like the screen | ✓ | Depends on print CSS | ✓ |
| Clickable links | ✓ | ✓ | Rarely documented |
| Searchable, copyable text | ✓ (invisible layer) | ✓ (real text) | ✗ |
| Text stays sharp at any zoom | ✗ (image, 2× retina) | ✓ (vector) | ✗ |

If your deck already prints cleanly and you want vector text, use a print-based tool such as [DeckTape](https://github.com/astefanutti/decktape). If printing breaks it, use fast-pdf-slide.

## Limitations

- **Selection is approximate.** The text layer is placed line by line, so drag-selection highlights may sit slightly off. The searched and copied text is exactly what the HTML contains.
- **Only real HTML text is searchable.** Text inside images, and text added with CSS `::before`/`::after`, is not.
- **Only `<a href>` links are restored.** Navigation done in JavaScript (`onclick`, `data-href`) is not.
- **Motion is frozen.** Videos become a single frame. Step-by-step reveals (fragments) are captured in their first state.
- **Inner scroll areas.** Only the part currently visible is captured.
- **Tested scope.** Tested on hand-built decks (1920×1080, 1440×810, 1600×900) using stacked or scrolling slides, with Chrome on macOS. reveal.js, Slidev, Marp, Windows and Linux are not tested yet.
- **Language.** `SKILL.md` and the console messages are in Korean. Claude follows them fine; an English translation is welcome.

## License

[MIT](LICENSE)
