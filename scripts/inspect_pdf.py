#!/usr/bin/env python3
"""만든 PDF 점검: 쪽별 링크 목록·글자 수 + 링크 영역을 빨간 상자로 그린 한 장짜리 미리보기.

미리보기는 사용자 폴더가 아니라 임시 점검 폴더에 만들고, 확인이 끝나면 --clean 으로 지운다.

사용법:
  python3 inspect_pdf.py deck.pdf                    # 임시 점검 폴더에 deck.sheet.png 생성
  python3 inspect_pdf.py deck.pdf --find "고객 문제" --text-boxes   # 검색 확인 + 글자 층 위치 표시
  python3 inspect_pdf.py --clean                     # 점검용 이미지 전부 삭제
"""
import argparse
import shutil
import sys
import tempfile
from pathlib import Path

try:
    import fitz  # PyMuPDF
    from PIL import Image, ImageDraw
except ImportError as e:  # pragma: no cover
    sys.exit(f"필요한 패키지가 없습니다 ({e.name}). 설치: pip install pymupdf pillow")


CHECK_DIR = Path(tempfile.gettempdir()) / "fast-pdf-slide-check"


def main():
    ap = argparse.ArgumentParser(description="PDF 쪽·링크를 점검하고 미리보기 시트를 만듭니다.")
    ap.add_argument("pdf", type=Path, nargs="?")
    ap.add_argument("--clean", action="store_true", help="임시 점검 폴더(미리보기·확대 이미지)를 지우고 끝낸다")
    ap.add_argument("--sheet", type=Path, help=f"미리보기 PNG 경로 (기본: {CHECK_DIR}/<이름>.sheet.png)")
    ap.add_argument("--cols", type=int, default=4, help="한 줄에 놓을 쪽 수 (기본 4)")
    ap.add_argument("--width", type=int, default=480, help="쪽 썸네일 너비 px (기본 480)")
    ap.add_argument("--find", action="append", default=[], help="검색해 볼 문구 (여러 번 지정 가능)")
    ap.add_argument("--text-boxes", action="store_true", help="숨은 글자 층 위치를 파란 상자로 표시")
    args = ap.parse_args()

    if args.clean:
        shutil.rmtree(CHECK_DIR, ignore_errors=True)
        print(f"점검용 이미지 삭제 완료: {CHECK_DIR}")
        return
    if not args.pdf:
        ap.error("점검할 PDF 경로를 주세요")

    doc = fitz.open(args.pdf)
    thumbs, total, chars = [], 0, 0
    for n, page in enumerate(doc, 1):
        links = page.get_links()
        total += len(links)
        chars += len("".join(page.get_text().split()))
        zoom = args.width / page.rect.width
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        d = ImageDraw.Draw(im)
        if args.text_boxes:
            for b in page.get_text("words"):
                d.rectangle([v * zoom for v in b[:4]], outline=(40, 110, 255), width=1)
        for L in links:
            r = L["from"] * zoom
            d.rectangle([r.x0, r.y0, r.x1, r.y1], outline=(230, 30, 30), width=2)
            where = L.get("uri") or f"→ {L.get('page', -1) + 1}쪽"
            print(f"{n:>3}쪽  {where}")
        d.rectangle([0, 0, 34, 18], fill=(0, 0, 0))
        d.text((4, 3), str(n), fill=(255, 255, 255))
        thumbs.append(im)

    cols = max(1, min(args.cols, len(thumbs)))
    tw, th, gap = thumbs[0].width, max(t.height for t in thumbs), 8
    rows = -(-len(thumbs) // cols)
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * gap, rows * th + (rows + 1) * gap), (200, 200, 200))
    for k, t in enumerate(thumbs):
        sheet.paste(t, (gap + (k % cols) * (tw + gap), gap + (k // cols) * (th + gap)))
    out = args.sheet or CHECK_DIR / f"{args.pdf.stem}.sheet.png"  # 사용자 폴더에 남기지 않는다
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    for q in args.find:
        hits = [n for n, pg in enumerate(doc, 1) if pg.search_for(q)]
        print(f"검색 '{q}': " + (", ".join(f"{n}쪽" for n in hits) if hits else "없음"))
    print(f"\n{doc.page_count}쪽 · 링크 {total}개 · 글자 {chars:,}자 · 미리보기 → {out}")


if __name__ == "__main__":
    main()
