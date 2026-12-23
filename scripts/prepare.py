#!/usr/bin/env python3
"""Prepare P&ID drawings for reading.

For every page of every PDF (or image) given, this script:
  * renders the page to PNG at a resolution high enough to read tags,
  * detects scanned pages (no text layer) and cleans them up:
    grayscale, deskew, even out lighting, boost contrast, sharpen,
  * writes an overview image of the whole sheet,
  * cuts the sheet into overlapping tiles so each one can be read in detail,
  * pulls tag-like strings from the PDF text layer when there is one
    (used later to check that nothing was missed).

Usage:
    python prepare.py DRAWING.pdf [MORE.pdf ...] --out work/
    python prepare.py scans/*.png --out work/ --dpi 300 --grid 4x3

Output (in --out):
    manifest.json             pages, tiles and their pixel boxes
    pNN/overview.png          whole sheet, about 2000 px wide
    pNN/tile_rRcC.png         overlapping tiles
    pNN/text_tags.json        tag candidates from the text layer (digital PDFs)

Needs: pymupdf, pillow, numpy  (pip install pymupdf pillow numpy)
"""
import argparse, json, math, re, sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps

try:
    import pymupdf
except ImportError:  # older installs
    import fitz as pymupdf

# Tags such as FT-101, FFIC-101A, XV-202, P-101A, TIC 301, LAL-104, I-101
TAG_RE = re.compile(r"\b([A-Z]{1,5})[-\s]?(\d{2,5}[A-Z]?)\b")
LINE_RE = re.compile(r"\b(\d{1,2}(?:\.\d)?)\"?-([A-Z]{1,4})-(\d{2,5}[A-Z]?)(?:-[A-Z0-9]+)?\b")
NOT_TAGS = {"DWG", "REV", "NOTE", "NOTES", "SHEET", "ISO", "ASTM", "API", "DN", "PN", "NPS", "SCH"}


def deskew(gray: Image.Image, max_deg: float = 3.0, step: float = 0.1) -> tuple[Image.Image, float]:
    """Find the small rotation that makes horizontal lines sharpest (projection profile)."""
    small = gray.copy()
    small.thumbnail((1400, 1400))
    a = 255 - np.asarray(small, dtype=np.float32)
    best, best_angle = -1.0, 0.0
    for ang in np.arange(-max_deg, max_deg + step / 2, step):
        r = Image.fromarray(a.astype(np.uint8)).rotate(float(ang), resample=Image.BILINEAR)
        prof = np.asarray(r, dtype=np.float32).sum(axis=1)
        score = float(np.var(prof))
        if score > best:
            best, best_angle = score, float(ang)
    if abs(best_angle) < 0.05:
        return gray, 0.0
    return gray.rotate(best_angle, resample=Image.BICUBIC, expand=True, fillcolor=255), best_angle


def clean_scan(img: Image.Image) -> tuple[Image.Image, dict]:
    gray = ImageOps.grayscale(img)
    gray, angle = deskew(gray)
    # flatten uneven lighting: divide by a heavily blurred background
    bg = gray.filter(ImageFilter.GaussianBlur(40))
    a = np.asarray(gray, dtype=np.float32) / np.maximum(np.asarray(bg, dtype=np.float32), 1) * 235
    gray = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    gray = ImageOps.autocontrast(gray, cutoff=1)
    gray = gray.filter(ImageFilter.UnsharpMask(radius=2, percent=140, threshold=3))
    return gray, {"deskew_deg": round(angle, 2), "cleaned": True}


def tiles_for(w: int, h: int, grid: str | None, target: int, overlap: float):
    if grid:
        cols, rows = (int(x) for x in grid.lower().split("x"))
    else:
        cols = max(1, math.ceil(w / target))
        rows = max(1, math.ceil(h / target))
    tw = w / (cols - (cols - 1) * overlap) if cols > 1 else w
    th = h / (rows - (rows - 1) * overlap) if rows > 1 else h
    out = []
    for r in range(rows):
        for c in range(cols):
            x0 = int(round(c * tw * (1 - overlap)))
            y0 = int(round(r * th * (1 - overlap)))
            x1 = min(w, int(round(x0 + tw)))
            y1 = min(h, int(round(y0 + th)))
            out.append({"row": r + 1, "col": c + 1, "box": [x0, y0, x1, y1]})
    return out


def text_tags(page) -> dict:
    words = page.get_text("text") or ""
    tags, lines = set(), set()
    up = words.upper().replace("”", '"')
    for m in LINE_RE.finditer(up):
        lines.add(m.group(0))
    # blank out line numbers and drawing numbers so they are not read as instrument tags
    up = LINE_RE.sub(" ", up)
    up = re.sub(r"\b[A-Z0-9]{1,6}-(?:PID|PFD|DWG|ISO)-[A-Z0-9-]+", " ", up)
    for m in TAG_RE.finditer(up):
        letters, num = m.group(1), m.group(2)
        if letters in NOT_TAGS:
            continue
        tags.add(f"{letters}-{num}")
    return {"tags": sorted(tags), "lines": sorted(lines), "has_text_layer": bool(words.strip())}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", help="PDF or image files")
    ap.add_argument("--out", default="work", help="output folder")
    ap.add_argument("--dpi", type=int, default=0, help="render resolution (default: 200 for digital, 300 for scans)")
    ap.add_argument("--grid", default=None, help="tile grid as COLSxROWS, e.g. 3x2 (default: automatic)")
    ap.add_argument("--tile", type=int, default=1600, help="target tile size in px when grid is automatic")
    ap.add_argument("--overlap", type=float, default=0.15, help="tile overlap fraction (0-0.4)")
    a = ap.parse_args()

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"pages": []}
    n = 0
    for src in a.inputs:
        p = Path(src)
        pages = []
        if p.suffix.lower() == ".pdf":
            doc = pymupdf.open(p)
            for i, page in enumerate(doc):
                info = text_tags(page)
                scanned = not info["has_text_layer"]
                dpi = a.dpi or (300 if scanned else 200)
                pix = page.get_pixmap(dpi=dpi)
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                pages.append((f"{p.name} page {i + 1}", img, scanned, info, dpi))
        else:
            img = Image.open(p).convert("RGB")
            pages.append((p.name, img, True, {"tags": [], "lines": [], "has_text_layer": False}, None))

        for label, img, scanned, info, dpi in pages:
            n += 1
            d = out / f"p{n:02d}"
            d.mkdir(exist_ok=True)
            notes = {"cleaned": False}
            if scanned:
                img, notes = clean_scan(img)
            else:
                img = ImageOps.grayscale(img)
            w, h = img.size
            ov = img.copy()
            ov.thumbnail((2000, 2000))
            ov.save(d / "overview.png")
            tl = tiles_for(w, h, a.grid, a.tile, max(0.0, min(0.4, a.overlap)))
            for t in tl:
                name = f"tile_r{t['row']}c{t['col']}.png"
                img.crop(t["box"]).save(d / name)
                t["file"] = f"{d.name}/{name}"
            (d / "text_tags.json").write_text(json.dumps(info, indent=2))
            manifest["pages"].append({
                "page": n, "source": label, "size_px": [w, h], "dpi": dpi, "scanned": scanned,
                "scan_cleanup": notes, "overview": f"{d.name}/overview.png", "tiles": tl,
                "text_layer_tags": len(info["tags"]),
            })
            kind = "scanned, cleaned" if scanned else "digital"
            print(f"page {n}: {label} ({kind}) {w}x{h}px, {len(tl)} tiles, {len(info['tags'])} text-layer tags")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"wrote {out / 'manifest.json'}")


if __name__ == "__main__":
    sys.exit(main())
