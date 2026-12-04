# fast-pdf-slide

**HTML 슬라이드 덱을 화면 그대로 PDF로 만듭니다. 링크는 그대로 눌리고, 글자는 그대로 검색됩니다.**

*Turn an HTML slide deck into a PDF that looks exactly like the screen, with links that still click and text you can still search.*

한국어 · [English](README.en.md)

![Claude Code skill](https://img.shields.io/badge/Claude%20Code-skill-6B5B95?style=flat-square)
![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](LICENSE)

![같은 샘플 덱을 브라우저 인쇄와 fast-pdf-slide로 변환해 비교한 그림](docs/demo.png)

## 왜 만들었나

HTML 덱을 브라우저 인쇄(Cmd+P, `page.pdf()`)로 뽑으면, 인쇄 엔진이 페이지를 다시 배치합니다. 그래서 직접 만든 덱은 자주 깨집니다. 슬라이드가 잘리고, 어두운 배경이 흰색이 되고, 목업 그림자가 네모 상자로 깨지고, 서서히 나타나는 요소는 안 보인 채로 남습니다.

화면을 캡처해서 PDF로 만들면 모양은 지켜집니다. 대신 PDF가 그림 묶음이 되어 링크가 끊기고, 글자 검색과 복사가 안 됩니다.

**fast-pdf-slide는 둘 다 해결합니다.** 슬라이드를 브라우저에 보이는 그대로 한 장씩 캡처한 뒤, 다음 두 가지를 다시 얹습니다.

- **누르면 열리는 링크**를 같은 자리에
- **보이지 않는 글자 층**을 얹어, Cmd+F 검색과 복사가 되게

## 기능

- **화면 그대로.** 슬라이드를 실제 크기(2배 레티나)로 찍습니다. 글꼴·이미지·영상·등장 애니메이션이 다 끝난 뒤에 찍습니다.
- **눌리는 링크.** 외부 주소·`mailto:`·`tel:`은 그대로 링크가 됩니다. 덱 안 이동(`#id`, `#3`)은 해당 PDF 쪽으로 가는 링크가 됩니다. 줄바꿈된 텍스트 링크는 줄마다, 카드를 감싼 링크는 카드 전체가 링크 영역이 됩니다.
- **검색·복사 가능.** 화면의 글자를 줄 단위로 이미지 뒤에 보이지 않게 넣습니다. 실제로 쓰인 글자만 담아서, 33장 덱 기준 용량이 0.1MB쯤 늘어납니다.
- **직접 만든 덱도 됩니다.**
  - 슬라이드를 자동으로 찾습니다(`.slide`, `[data-slide]`, `.reveal .slides > section` 등).
  - 덱이 원래 쓰는 방법(→ 키, `#번호`)으로 넘깁니다.
  - 그래도 안 넘어가면 해당 장을 강제로 띄우고 경고를 남깁니다.
- **화면 장치는 빼고 찍습니다.** 슬라이드 밖에 떠 있는 이동 버튼·진행바·툴바·발표 노트는 자동으로 숨깁니다.
- **스스로 확인합니다.** 만든 PDF를 다시 열어 쪽 수·링크 수·글자 수가 기대값과 맞는지 봅니다.
- **PDF 하나만 남깁니다.**
  - 캡처 이미지는 메모리에만 있다가 사라집니다.
  - 이미 있는 PDF는 덮어쓰지 않고 `_2`, `_3`을 붙입니다.
  - 내 컴퓨터 파일(`file://`)로 가는 링크는 기본으로 뺍니다. 받는 사람에게 열리지 않고, 내 폴더 경로가 드러나기 때문입니다.

## 설치

### Claude Code

```bash
git clone https://github.com/new-rim/fast-pdf-slide.git ~/.claude/skills/fast-pdf-slide
pip install -r ~/.claude/skills/fast-pdf-slide/requirements.txt
```

설치된 Google Chrome을 사용합니다. Chrome이 없으면 `python3 -m playwright install chromium`을 실행하세요.

이후 Claude Code에서 `/fast-pdf-slide 덱.html`이라고 치거나, 그냥 말로 부탁하면 됩니다.

### 다른 에이전트, 또는 에이전트 없이

평범한 Python 명령줄 도구입니다. 에이전트에게 `SKILL.md`를 읽히거나, 아래처럼 직접 실행하면 됩니다.

## 사용법

### Claude Code에서

> "~/decks/pitch.html PDF로 만들어줘"
>
> "이 덱 PDF로 뽑아줘, 10MB 안 넘게"

Claude가 하는 일:

1. 변환을 돌립니다.
2. 모든 쪽을 모은 미리보기로 점검합니다(링크는 빨간 상자, 글자는 파란 상자).
3. 점검용 이미지를 지웁니다.
4. 쪽 수·링크 수·검색되는 글자 수·경고를 알려 줍니다.

### 터미널에서

```bash
# 1. 변환 (덱.html 옆에 덱.pdf 생성)
python3 scripts/slides_to_pdf.py 덱.html

# 2. 점검: 쪽별 링크, 문구 검색, 임시 폴더에 미리보기 생성
python3 scripts/inspect_pdf.py 덱.pdf --find "3분기 매출" --text-boxes

# 3. 점검용 이미지 정리
python3 scripts/inspect_pdf.py --clean
```

한 장에 1초쯤 걸립니다. 시험해 보니 1920×1080 덱 33장이 약 30초, 14.5MB였습니다.

## 옵션

| 옵션 | 기본 | 설명 |
|---|---|---|
| `-o, --out` | `<이름>.pdf` | 출력 경로 (지정하면 덮어씀) |
| `--selector` | 자동 | 슬라이드 CSS 선택자 |
| `--size WxH` | 자동 | 슬라이드 크기 (가장 흔한 슬라이드 크기 → `@page` 크기 → 1920×1080) |
| `--scale` | 2 | 캡처 배율 (2 = 레티나) |
| `--format` | jpeg | `jpeg` / `png` (png는 용량 3–5배) |
| `--quality` | 90 | jpeg 품질. 제출 용량 제한에는 `--scale 1.5 --quality 80` |
| `--wait` | 400 | 장마다 추가 대기(ms). 애니메이션 도중에 찍히면 늘리세요 |
| `--mode` | auto | `nav`(한 자리에 겹친 덱) / `scroll`(세로로 이어진 덱) / `force`(강제 표시) |
| `--hide` | — | 추가로 숨길 CSS 선택자 |
| `--no-text` | 끔 | 글자 층 없이 순수 이미지 PDF |
| `--keep-file-links` | 끔 | `file://` 링크 유지 |
| `--keep-images DIR` | — | 장별 캡처 이미지와 `links.json`도 저장 |

## 동작 방식

1. 헤드리스 Chrome으로 덱을 열고, 화면 크기를 슬라이드 크기와 똑같이 맞춥니다. 그러면 덱의 자동 맞춤 배율이 정확히 1배가 됩니다.
2. 덱 자체의 이동 방식으로 한 장씩 띄우고, 글꼴·이미지·영상·애니메이션을 기다립니다.
3. 슬라이드 밖에 고정된 요소를 숨기고, 슬라이드만 캡처합니다.
4. 보이는 `<a href>`와 글자의 위치를 줄 단위로 잽니다(슬라이드 기준 비율).
5. PyMuPDF로 PDF를 만듭니다.
   - 쪽마다 이미지 한 장 (쪽 크기 = 슬라이드 px × 0.75pt)
   - 그 위에 링크
   - 보이지 않는 글자 (한글·영문을 함께 담는 글꼴, 쓰인 글자만 포함)
6. 만든 PDF를 다시 열어 쪽·링크·글자 수를 확인합니다.

## 다른 방법과 비교

| | fast-pdf-slide | 브라우저 인쇄 / 인쇄 방식 도구 | 일반적인 캡처 방식 도구 |
|---|---|---|---|
| 화면과 똑같은 모양 | ✓ | 인쇄용 CSS에 따라 다름 | ✓ |
| 눌리는 링크 | ✓ | ✓ | 언급된 경우가 드묾 |
| 글자 검색·복사 | ✓ (보이지 않는 글자 층) | ✓ (실제 글자) | ✗ |
| 확대해도 선명한 글자 | ✗ (이미지, 2배 레티나) | ✓ (벡터) | ✗ |

덱이 인쇄로도 깨지지 않고 벡터 글자가 필요하다면 [DeckTape](https://github.com/astefanutti/decktape) 같은 인쇄 방식 도구가 낫습니다. 인쇄하면 깨지는 덱이라면 fast-pdf-slide를 쓰세요.

## 한계

- **드래그 선택은 근사값입니다.** 글자 층을 줄 단위로 맞추기 때문에, 드래그할 때 선택 영역이 실제 글자와 조금 어긋날 수 있습니다. 검색·복사되는 내용은 HTML 글자 그대로입니다.
- **HTML 글자만 검색됩니다.** 이미지 속 글자와 CSS `::before`/`::after`로 넣은 글자는 검색되지 않습니다.
- **`<a href>` 링크만 살립니다.** 자바스크립트로 이동하는 버튼(`onclick`, `data-href`)은 링크로 남지 않습니다.
- **움직임은 멈춘 상태로 찍힙니다.** 영상은 한 장면만 들어가고, 단계적으로 나타나는 요소는 첫 상태로 찍힙니다.
- **슬라이드 안 스크롤 영역**은 보이는 부분만 찍힙니다.
- **시험한 범위.** 직접 만든 덱(1920×1080, 1440×810, 1600×900, 한 자리에 겹친 덱·세로로 이어진 덱)을 macOS Chrome에서 시험했습니다. reveal.js·Slidev·Marp, Windows·Linux는 아직 시험하지 않았습니다.
- **언어.** `SKILL.md`와 실행 메시지는 한국어입니다. Claude는 언어와 상관없이 잘 따릅니다.

## 라이선스

[MIT](LICENSE)
