#!/usr/bin/env python3
"""슬라이드형 HTML → 이미지 PDF (+ 링크 복원).

브라우저 인쇄(Cmd+P)로 바로 PDF를 만들면 레이아웃이 깨지는 덱을 위해,
슬라이드를 한 장씩 실제 화면 그대로 캡처해 PDF 페이지로 쌓고,
HTML에서 클릭되던 <a href> 자리에 PDF 링크를 다시 얹는다.

사용법:
  python3 slides_to_pdf.py deck.html                 # deck.pdf 를 옆에 생성
  python3 slides_to_pdf.py deck.html -o out.pdf --format png --scale 2
  python3 slides_to_pdf.py deck.html --selector ".page" --hide ".toolbar"

필요: pip install playwright pymupdf   (브라우저는 설치된 Google Chrome 사용)
"""
import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

try:
    import fitz  # PyMuPDF
    from playwright.sync_api import sync_playwright
except ImportError as e:  # pragma: no cover
    sys.exit(f"필요한 패키지가 없습니다 ({e.name}). 설치: pip install playwright pymupdf")

AUTO_SELECTORS = [".slide", "[data-slide]", ".reveal .slides > section", ".page", "body > section"]
PX_TO_PT = 0.75  # CSS 1px = 0.75pt (96dpi)

# ── 브라우저 쪽 스크립트 ────────────────────────────────────────────────

# 슬라이드를 찾아 data-h2p-i 로 번호를 매기고, 크기 단서와 보이는 슬라이드 판별 함수를 심는다.
SETUP_JS = r"""
(sels) => {
  window.__h2pVisible = () => {
    const S = [...document.querySelectorAll('[data-h2p-i]')];
    let best = -1, bestScore = 0, full = 0;
    S.forEach((s, i) => {
      const cs = getComputedStyle(s);
      if (cs.display === 'none' || cs.visibility === 'hidden') return;
      const r = s.getBoundingClientRect();
      const ix = Math.max(0, Math.min(r.right, innerWidth) - Math.max(r.left, 0));
      const iy = Math.max(0, Math.min(r.bottom, innerHeight) - Math.max(r.top, 0));
      if (!ix || !iy) return;
      let op = 1;
      for (let e = s; e && e.nodeType === 1; e = e.parentElement) op *= parseFloat(getComputedStyle(e).opacity);
      const score = (ix * iy) / (innerWidth * innerHeight) * op;
      if (score > 0.5) full++;
      if (score > bestScore + 1e-6) { bestScore = score; best = i; }
    });
    return {best, full};
  };
  for (const sel of sels) {
    let els;
    try { els = [...document.querySelectorAll(sel)]; } catch { continue; }
    els = els.filter(e => !els.some(o => o !== e && o.contains(e)));
    if (!els.length) continue;
    els.forEach((e, i) => e.setAttribute('data-h2p-i', i));
    let page = null;
    for (const sh of document.styleSheets) {
      let rules; try { rules = sh.cssRules; } catch { continue; }
      for (const r of rules) if (r.type === CSSRule.PAGE_RULE && r.style.size) page = r.style.size;
    }
    return {selector: sel, count: els.length, sizes: els.map(e => [e.offsetWidth, e.offsetHeight]),
            page, title: document.title};
  }
  return null;
}
"""

# 슬라이드가 문서 흐름에 차례로 놓였으면 scroll, 한 자리에 겹쳐 있으면 nav.
MODE_JS = r"""
() => {
  const rs = [...document.querySelectorAll('[data-h2p-i]')].map(s => s.getBoundingClientRect());
  if (rs.length < 2) return 'nav';
  let v = true, h = true;
  for (let i = 1; i < rs.length; i++) {
    if (!(rs[i].height > 0 && rs[i].top >= rs[i - 1].bottom - 2)) v = false;
    if (!(rs[i].width > 0 && rs[i].left >= rs[i - 1].right - 2)) h = false;
  }
  return v || h ? 'scroll' : 'nav';
}
"""

WAIT_VISIBLE_JS = r"""
async ([i, ms]) => {
  const t0 = performance.now();
  while (performance.now() - t0 < ms) {
    if (window.__h2pVisible().best === i) return true;
    await new Promise(r => setTimeout(r, 40));
  }
  return window.__h2pVisible().best === i;
}
"""

# 다른 방법이 다 안 될 때: 대상 슬라이드만 강제로 보이게 한다.
FORCE_JS = r"""
(i) => {
  document.querySelectorAll('[data-h2p-i]').forEach((s, k) => {
    for (const p of ['display', 'visibility', 'opacity', 'z-index']) s.style.removeProperty(p);
    if (k !== i) { s.style.setProperty('display', 'none', 'important'); return; }
    s.style.setProperty('visibility', 'visible', 'important');
    s.style.setProperty('opacity', '1', 'important');
    s.style.setProperty('z-index', '2147483000', 'important');
    if (getComputedStyle(s).display === 'none') s.style.setProperty('display', 'block', 'important');
  });
}
"""

# 슬라이드 밖의 fixed/sticky 요소(이동 버튼·도움말·진행바·노트 패널)와 --hide 대상을 숨긴다.
HIDE_JS = r"""
(extra) => {
  if (!document.getElementById('h2p-style')) {
    const st = document.createElement('style');
    st.id = 'h2p-style';
    st.textContent = '[data-h2p-hide]{visibility:hidden!important}' +
      (extra ? `${extra}{visibility:hidden!important}` : '');
    document.head.append(st);
  }
  const S = [...document.querySelectorAll('[data-h2p-i]')];
  let n = 0;
  for (const el of document.body.querySelectorAll('*')) {
    if (el.hasAttribute('data-h2p-hide')) continue;
    const pos = getComputedStyle(el).position;
    if (pos !== 'fixed' && pos !== 'sticky') continue;
    if (S.some(s => s.contains(el) || el.contains(s))) continue;
    el.setAttribute('data-h2p-hide', ''); n++;
  }
  return n;
}
"""

# 글꼴·이미지·영상·진행 중인 애니메이션이 끝날 때까지 기다린다(각 항목 최대 ms).
SETTLE_JS = r"""
async ([i, ms]) => {
  const s = document.querySelector(`[data-h2p-i="${i}"]`);
  const until = p => Promise.race([p, new Promise(r => setTimeout(r, ms))]);
  const on = (el, evs) => new Promise(r => evs.forEach(ev => el.addEventListener(ev, r, {once: true})));
  s.querySelectorAll('img[loading="lazy"]').forEach(im => { im.loading = 'eager'; });
  await until(document.fonts.ready);
  const imgs = [...s.querySelectorAll('img')].filter(im => !im.complete);
  await until(Promise.all(imgs.map(im => on(im, ['load', 'error']))));
  const vids = [...s.querySelectorAll('video')].filter(v => v.readyState < 2 && v.preload !== 'none');
  await until(Promise.all(vids.map(v => on(v, ['loadeddata', 'error']))));
  const anims = document.getAnimations().filter(a =>
    a.playState === 'running' && Number.isFinite(a.effect?.getComputedTiming?.().endTime));
  await until(Promise.all(anims.map(a => a.finished.catch(() => {}))));
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  return imgs.filter(im => !im.complete).length;
}
"""

# 슬라이드 안의 링크 위치를 슬라이드 기준 비율(0~1)로 뽑는다.
LINKS_JS = r"""
([i, keepFile]) => {
  const S = [...document.querySelectorAll('[data-h2p-i]')];
  const slide = S[i], sr = slide.getBoundingClientRect();
  const base = location.href.split('#')[0];
  const INLINE = new Set(['inline', 'contents']);
  const links = [], skipped = [];
  for (const a of slide.querySelectorAll('a')) {
    const raw = a.getAttribute('href') ?? a.getAttribute('xlink:href');
    if (raw == null) continue;
    const label = (a.textContent || a.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 50);
    const skip = why => skipped.push({href: raw, label, why});
    const t = raw.trim();
    if (!t || t === '#' || /^javascript:/i.test(t)) { skip('script'); continue; }
    if (a.checkVisibility && !a.checkVisibility({opacityProperty: true, visibilityProperty: true})) { skip('hidden'); continue; }
    let u; try { u = new URL(t, document.baseURI); } catch { skip('invalid'); continue; }
    let target;
    if (u.href.split('#')[0] === base) {
      if (!u.hash) { skip('self'); continue; }
      const id = decodeURIComponent(u.hash.slice(1));
      const el = document.getElementById(id);
      let pg = el ? S.findIndex(s => s.contains(el)) : -1;
      if (pg < 0 && /^\/?\d+$/.test(id)) { const n = parseInt(id.replace('/', ''), 10); if (n >= 1 && n <= S.length) pg = n - 1; }
      if (pg < 0) { skip('anchor'); continue; }
      target = {kind: 'goto', page: pg};
    } else if (u.protocol === 'file:' && !keepFile) { skip('file'); continue; }
    else target = {kind: 'uri', uri: u.href};

    const disp = getComputedStyle(a).display;
    let rects;
    if (!INLINE.has(disp)) rects = [a.getBoundingClientRect()];
    else {
      const kids = [...a.querySelectorAll('*')].filter(d => {
        const dd = getComputedStyle(d).display; return dd !== 'none' && !INLINE.has(dd);
      });
      if (disp === 'contents' || kids.length) {  // 블록을 감싼 카드형 링크: 전체 영역 하나로
        let L = Infinity, T = Infinity, R = -Infinity, B = -Infinity;
        const parts = kids.length ? kids : [a];  // a 자체 상자는 줄 전체 폭으로 잡혀 넓어진다
        for (const r of parts.map(k => k.getBoundingClientRect())) {
          if (r.width < 1 || r.height < 1) continue;
          L = Math.min(L, r.left); T = Math.min(T, r.top); R = Math.max(R, r.right); B = Math.max(B, r.bottom);
        }
        rects = R > L ? [new DOMRect(L, T, R - L, B - T)] : [];
      } else rects = [...a.getClientRects()];  // 줄바꿈된 텍스트 링크: 줄마다
    }
    let kept = 0;
    for (const r of rects) {
      const L = Math.max(r.left, sr.left), T = Math.max(r.top, sr.top);
      const R = Math.min(r.right, sr.right), B = Math.min(r.bottom, sr.bottom);
      if (R - L < 2 || B - T < 2) continue;
      links.push({...target, label, x: (L - sr.left) / sr.width, y: (T - sr.top) / sr.height,
                  w: (R - L) / sr.width, h: (B - T) / sr.height});
      kept++;
    }
    if (!kept) skip('offslide');
  }
  return {links, skipped};
}
"""

# 슬라이드에 보이는 글자를 줄 단위 조각으로 뽑는다(위치는 슬라이드 기준 비율).
# 한 줄짜리 글자 덩어리는 통째로, 여러 줄로 접힌 덩어리만 한 글자씩 재서 빠르게 처리한다.
TEXT_JS = r"""
(i) => {
  const s = document.querySelector(`[data-h2p-i="${i}"]`), sr = s.getBoundingClientRect();
  const SKIP = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'TEXTAREA', 'OPTION']);
  const seen = new Map();
  const shown = el => {
    if (!seen.has(el)) seen.set(el, !SKIP.has(el.tagName) &&
      (!el.checkVisibility || el.checkVisibility({opacityProperty: true, visibilityProperty: true})));
    return seen.get(el);
  };
  const runs = [];
  let cur = null;
  const flush = () => {
    if (cur && cur.text.trim()) runs.push(cur);
    cur = null;
  };
  const add = (text, r) => {
    if (r.width < 0.5 || r.height < 0.5) return;  // 접힌 공백
    if (r.right <= sr.left || r.left >= sr.right || r.bottom <= sr.top || r.top >= sr.bottom) { flush(); return; }
    const body = text.replace(/\s+/g, ' ');
    if (cur && Math.abs(r.top - cur.t0) < r.height * 0.4 && r.left > cur.e - r.height * 0.3 && r.left - cur.e < r.height * 1.2) {
      const gap = r.left - cur.e > r.height * 0.15 && !cur.text.endsWith(' ') && !body.startsWith(' ');
      cur.text += (gap ? ' ' : '') + body;
      if (body.trim()) cur.r = r.right;
      cur.e = r.right; cur.t = Math.min(cur.t, r.top); cur.b = Math.max(cur.b, r.bottom);
    } else {
      flush();
      if (!body.trim()) return;
      const lead = body.startsWith(' ') ? r.height * 0.25 : 0;
      cur = {text: body.trimStart(), l: r.left + lead, t: r.top, t0: r.top, r: r.right, e: r.right, b: r.bottom};
    }
  };
  const range = document.createRange();
  const walker = document.createTreeWalker(s, NodeFilter.SHOW_TEXT);
  for (let n; (n = walker.nextNode());) {
    if (!n.data.trim() || !n.parentElement || !shown(n.parentElement)) continue;
    range.selectNodeContents(n);
    const all = range.getClientRects();
    if (all.length === 1) { add(n.data, all[0]); continue; }
    for (let k = 0; k < n.data.length;) {
      const len = n.data.codePointAt(k) > 0xffff ? 2 : 1;
      range.setStart(n, k); range.setEnd(n, k + len);
      const rs = range.getClientRects();
      if (rs.length) add(n.data.slice(k, k + len), rs[0]);
      k += len;
    }
  }
  flush();
  return runs.map(u => ({text: u.text.trimEnd(), x: (u.l - sr.left) / sr.width, y: (u.t - sr.top) / sr.height,
                         w: (u.r - u.l) / sr.width, h: (u.b - u.t) / sr.height}));
}
"""

SKIP_REASON = {
    "file": "로컬 파일 링크(받는 사람에게 열리지 않음) — --keep-file-links 로 유지 가능",
    "anchor": "문서 안 대상(#id)을 찾지 못함",
    "hidden": "화면에 보이지 않는 링크",
    "offslide": "슬라이드 영역 밖이거나 크기 0",
    "invalid": "주소 형식 오류",
}


# ── 캡처 ────────────────────────────────────────────────────────────────

def parse_size(text):
    m = re.fullmatch(r"\s*(\d+)\s*[x×]\s*(\d+)\s*", text or "")
    if not m:
        raise argparse.ArgumentTypeError("크기는 1920x1080 형식으로 적어 주세요")
    return int(m.group(1)), int(m.group(2))


def pick_size(info):
    """가장 흔한 슬라이드 크기 → @page 크기 → 1920x1080 순서로 고른다."""
    sizes = Counter(tuple(s) for s in info["sizes"] if s[0] > 100 and s[1] > 100)
    if sizes:
        return sizes.most_common(1)[0][0]
    m = re.fullmatch(r"\s*([\d.]+)px\s+([\d.]+)px\s*", info.get("page") or "")
    if m:
        return round(float(m.group(1))), round(float(m.group(2)))
    return 1920, 1080


def launch(p):
    errors = []
    for kw in ({"channel": "chrome"}, {}):
        try:
            return p.chromium.launch(**kw)
        except Exception as e:  # noqa: BLE001
            errors.append(str(e).splitlines()[0])
    sys.exit("브라우저를 열 수 없습니다. Google Chrome을 설치하거나 `python3 -m playwright install chromium` 을 실행하세요.\n"
             + "\n".join(errors))


def open_page(browser, url, size, scale, selectors):
    ctx = browser.new_context(viewport={"width": size[0], "height": size[1]}, device_scale_factor=scale)
    page = ctx.new_page()
    page.goto(url, wait_until="load", timeout=90_000)
    try:
        page.wait_for_load_state("networkidle", timeout=8_000)
    except Exception:  # noqa: BLE001 — 계속 요청하는 페이지도 있다
        pass
    page.evaluate("document.fonts.ready.then(() => true)")
    return ctx, page, page.evaluate(SETUP_JS, selectors)


class Navigator:
    """슬라이드 i 를 화면에 띄운다: 스크롤 / 키보드 / 해시 / 강제 표시 순."""

    def __init__(self, page, mode):
        self.page, self.mode = page, mode

    def show(self, i):
        page = self.page
        if self.mode == "scroll":
            page.evaluate("i => document.querySelector(`[data-h2p-i=\"${i}\"]`)"
                          ".scrollIntoView({block: 'start', inline: 'start'})", i)
            return "scroll"
        if self.mode == "nav":
            cur = page.evaluate("window.__h2pVisible()")["best"]
            if cur == i:
                return "nav"
            key = "Home" if i == 0 else "ArrowRight" if cur == i - 1 else None
            if key:
                page.keyboard.press(key)
                if page.evaluate(WAIT_VISIBLE_JS, [i, 3000]):
                    return "nav"
            page.evaluate("i => { location.hash = '#' + (i + 1); }", i)
            if page.evaluate(WAIT_VISIBLE_JS, [i, 1500]):
                return "nav"
            self.mode = "force"  # 한 번 강제로 바꾸면 덱 자체 이동과 섞이지 않게 끝까지 강제
        page.evaluate(FORCE_JS, i)
        return "force"


def capture(args, url):
    shots, warnings = [], []
    with sync_playwright() as p:
        browser = launch(p)
        size = args.size or (1920, 1080)
        ctx, page, info = open_page(browser, url, size, args.scale, args.selectors)
        if not info:
            sys.exit(f"슬라이드를 찾지 못했습니다 (찾은 선택자: {', '.join(args.selectors)}). --selector 로 지정해 주세요.")
        if not args.size and pick_size(info) != size:
            size = pick_size(info)
            ctx.close()
            ctx, page, info = open_page(browser, url, size, args.scale, [info["selector"]])

        mode = args.mode if args.mode != "auto" else page.evaluate(MODE_JS)
        if mode == "nav" and info["count"] > 1 and page.evaluate("window.__h2pVisible()")["full"] > 1:
            mode = "force"  # 모든 장이 한 자리에 겹쳐 다 보이는 경우
        nav = Navigator(page, mode)
        print(f"· 슬라이드 {info['count']}장 ({info['selector']}) · {size[0]}×{size[1]} @{args.scale}x · {mode} 모드")

        for i in range(info["count"]):
            how = nav.show(i)
            page.evaluate(HIDE_JS, args.hide)
            page.wait_for_timeout(args.wait)
            pending = page.evaluate(SETTLE_JS, [i, 5000])
            if pending:
                warnings.append(f"{i + 1}장: 이미지 {pending}개가 아직 불러와지지 않은 채 캡처됨")
            if how == "force":
                warnings.append(f"{i + 1}장: 덱 이동이 통하지 않아 강제로 띄움 — 결과 확인 필요")
            shot = page.locator(f'[data-h2p-i="{i}"]').screenshot(
                type=args.format, quality=args.quality if args.format == "jpeg" else None,
                animations="disabled", caret="hide", scale="device", timeout=30_000)
            found = page.evaluate(LINKS_JS, [i, args.keep_file_links])
            for s in found["skipped"]:
                if s["why"] in SKIP_REASON:
                    warnings.append(f"{i + 1}장: 링크 제외 '{s['label'] or s['href']}' ({s['href']}) — {SKIP_REASON[s['why']]}")
            text = page.evaluate(TEXT_JS, i) if args.text else []
            shots.append({"image": shot, "links": found["links"], "text": text})
            print(f"  {i + 1:>3}/{info['count']}  링크 {len(found['links'])}" + ("  (강제)" if how == "force" else ""))
        ctx.close()
        browser.close()
    return info, size, shots, warnings


# ── PDF ─────────────────────────────────────────────────────────────────

def add_text_layer(page, runs, pw, ph, font):
    """보이지 않는 글자(render_mode=3)를 캡처 이미지 위 같은 자리에 얹어 검색·복사가 되게 한다."""
    tw = fitz.TextWriter(page.rect)
    mid = (font.ascender + font.descender) / 2
    for u in runs:
        w, h = u["w"] * pw, u["h"] * ph
        unit = font.text_length(u["text"], fontsize=1)
        if unit <= 0 or w <= 0 or h <= 0:
            continue
        guess = h / 1.25  # 줄 상자 높이로 짐작한 글자 크기
        fs = min(max(w / unit, guess * 0.5), guess * 2)  # 폭에 맞추되 터무니없는 크기는 막는다
        tw.append((u["x"] * pw, u["y"] * ph + h / 2 + mid * fs), u["text"], font=font, fontsize=fs)
    tw.write_text(page, render_mode=3)


def build_pdf(out, size, shots, title):
    pw, ph = size[0] * PX_TO_PT, size[1] * PX_TO_PT
    doc = fitz.open()
    font = fitz.Font("cjk")  # 한글·영문·기호를 함께 담는 글꼴, 저장할 때 쓴 글자만 남긴다
    for s in shots:
        page = doc.new_page(width=pw, height=ph)
        page.insert_image(fitz.Rect(0, 0, pw, ph), stream=s["image"])
        if s["text"]:
            add_text_layer(page, s["text"], pw, ph, font)
    if any(s["text"] for s in shots):
        doc.subset_fonts()
    for n, s in enumerate(shots):  # 페이지가 다 생긴 뒤에 넣어야 문서 내 이동 링크가 걸린다
        page = doc[n]
        for L in s["links"]:
            r = fitz.Rect(L["x"] * pw, L["y"] * ph, (L["x"] + L["w"]) * pw, (L["y"] + L["h"]) * ph)
            if L["kind"] == "uri":
                page.insert_link({"kind": fitz.LINK_URI, "from": r, "uri": L["uri"]})
            else:
                page.insert_link({"kind": fitz.LINK_GOTO, "from": r, "page": L["page"], "to": fitz.Point(0, 0)})
    doc.set_metadata({"title": title or out.stem, "creator": "fast-pdf-slide (slides_to_pdf.py)"})
    doc.save(out, garbage=3, deflate=True)
    doc.close()


def default_out(src):
    out = src.with_suffix(".pdf")
    n = 2
    while out.exists():  # 기존 PDF는 덮어쓰지 않는다
        out = src.with_name(f"{src.stem}_{n}.pdf")
        n += 1
    return out


def main():
    ap = argparse.ArgumentParser(description="슬라이드형 HTML을 캡처 이미지 PDF로 만들고 링크를 복원합니다.")
    ap.add_argument("input", help="HTML 파일 경로 또는 http(s) 주소")
    ap.add_argument("-o", "--out", type=Path, help="출력 PDF (기본: 입력 옆 <이름>.pdf, 있으면 _2, _3 …)")
    ap.add_argument("--selector", help="슬라이드 선택자 (기본: 자동 — " + ", ".join(AUTO_SELECTORS) + ")")
    ap.add_argument("--size", type=parse_size, help="슬라이드 크기 WxH (기본: 자동 감지)")
    ap.add_argument("--scale", type=float, default=2, help="캡처 배율 (기본 2 = 레티나 선명도)")
    ap.add_argument("--format", choices=["jpeg", "png"], default="jpeg", help="이미지 형식 (기본 jpeg)")
    ap.add_argument("--quality", type=int, default=90, help="jpeg 품질 1–100 (기본 90)")
    ap.add_argument("--wait", type=int, default=400, help="장마다 추가 대기 ms (기본 400)")
    ap.add_argument("--mode", choices=["auto", "nav", "scroll", "force"], default="auto",
                    help="슬라이드 띄우는 방식 (기본 auto)")
    ap.add_argument("--hide", default="", help="캡처에서 숨길 CSS 선택자 (쉼표로 여러 개)")
    ap.add_argument("--keep-file-links", action="store_true", help="로컬 파일(file://) 링크도 유지")
    ap.add_argument("--keep-images", type=Path, help="캡처 이미지와 links.json 을 이 폴더에 저장")
    ap.add_argument("--no-text", dest="text", action="store_false", help="검색되는 글자 층을 넣지 않음")
    args = ap.parse_args()
    started = time.monotonic()
    args.selectors = [args.selector] if args.selector else AUTO_SELECTORS

    if re.match(r"https?://", args.input):
        url, src = args.input, Path(re.sub(r"\W+", "_", args.input.split("//", 1)[1]).strip("_") or "slides")
    else:
        src = Path(args.input).expanduser().resolve()
        if not src.exists():
            sys.exit(f"파일이 없습니다: {src}")
        url = src.as_uri()
    out = (args.out.expanduser().resolve() if args.out else default_out(src if src.is_absolute() else Path.cwd() / src))

    info, size, shots, warnings = capture(args, url)
    out.parent.mkdir(parents=True, exist_ok=True)
    build_pdf(out, size, shots, info.get("title"))

    if args.keep_images:
        args.keep_images.mkdir(parents=True, exist_ok=True)
        ext = "jpg" if args.format == "jpeg" else "png"
        for n, s in enumerate(shots, 1):
            (args.keep_images / f"slide-{n:02d}.{ext}").write_bytes(s["image"])
        (args.keep_images / "links.json").write_text(json.dumps(
            [{"slide": n, "links": s["links"]} for n, s in enumerate(shots, 1)], ensure_ascii=False, indent=2))

    # 검증: 저장된 PDF를 다시 열어 페이지·링크 수와 꺼낼 수 있는 글자 수를 맞춰 본다.
    doc = fitz.open(out)
    pages, got = doc.page_count, sum(len(pg.get_links()) for pg in doc)
    chars = sum(len(re.sub(r"\s", "", pg.get_text())) for pg in doc)
    doc.close()
    want = sum(len(s["links"]) for s in shots)
    uri = sum(1 for s in shots for L in s["links"] if L["kind"] == "uri")
    want_chars = sum(len(re.sub(r"\s", "", u["text"])) for s in shots for u in s["text"])
    print(f"\n✓ {pages}쪽 PDF · 링크 {got}개 (외부 {uri} · 문서 안 이동 {want - uri})"
          + ("" if (pages, got) == (len(shots), want) else f"  ✗ 기대값 {len(shots)}쪽·{want}개와 다름"))
    if args.text:
        print(f"✓ 검색되는 글자 {chars:,}자" + ("" if chars == want_chars else f"  ✗ 기대값 {want_chars:,}자와 다름"))
    for w in warnings:
        print("⚠ " + w)
    print(f"→ {out}  ({out.stat().st_size / 1_048_576:.1f} MB · {time.monotonic() - started:.0f}초)")


if __name__ == "__main__":
    main()
