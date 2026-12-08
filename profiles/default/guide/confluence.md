# Confluence 임베드 버전

사용자가 Confluence·임베드를 요청할 때만 만든다. 2026-09 에 여러 시각화 도구를 Confluence(제어할 수 없는 host)에 임베드하다 여러 번 실패하면서 얻은 규칙이다.

## 붙이는 곳

- Confluence 의 Forge 앱 매크로 **"Advanced HTML & Iframe Embed"** 에 붙인다. 매크로는 HTML 을 페이지 **안에** 저장하므로 따로 호스팅할 것이 없다.
- **블로그 · 페이지에 붙이는 임베드는 스크롤바 없이 조작되는 블록이 기본이다** (사용자가 따로 지시할 때만 페이지 전체를 넣는다).
  - 글(요약 · 표 · 결정 항목)은 Confluence 본문에 쓰고, 임베드에는 **만져 봐야 하는 패널만** 블록으로 넣는다 — 도식 + 조작부 한 벌, 사례 카드 묶음처럼. 블록마다 매크로 하나.
  - 블록 안에도, 블록 전체에도 세로 스크롤이 없어야 한다. 매크로 높이(`htmlHeight`)는 블록의 실제 높이로 주고(`embed.py --block NAME --measure`), 1000 고정에 안쪽 스크롤을 두지 않는다.
  - 높이가 상태마다 다르면(단계 · 사례 선택) 가장 큰 상태로 잰다(`--click <선택자>`). 여러 장 쌓이는 카드는 블록 안에서 **하나씩 고르는 선택 버튼**으로 바꿔 높이를 한 장 분으로 묶는다.
  - 좁은 폭(680–760)에서 한 열로 쌓여 높아지면, 블록 모드(`html.ikblock`)에서는 두 열을 유지하고 그림 `max-height` 를 낮춰 높이를 줄인다.
  - 이유: (2026-12-08 "confluence blog post에 첨부되는 html 임베딩 블록에서는 스크롤바 없이 interaction 할 수 있게 해. 이런 작은 블록 내에서의 scroll은 user experience를 낮춰") — 보고서 전체를 높이 1000 블록에 넣고 안쪽에서 스크롤하게 했다.
- **임베드 HTML 의 화면 문구는 영어로만 쓴다** — 글 본문이 한국어여도 제목 · 단계 설명 · 범례 · 버튼 · 툴팁 · 패널 표 · `<title>` · `lang="en"` 전부. 한국어 원본 HTML 이 있으면 임베드용 영어판을 따로 만들어 붙인다. `embed.py` 는 한글 문구가 남으면 경고한다(주석 · 데이터 블록 제외).
  - 이유: (2026-12-08 "앞으로 confluence page에 임베딩할 때는 html을 영문으로만 임베딩 해.")
- 페이지 전체를 넣으라는 지시가 있을 때만: `<page>.confluence.html` 원문 + 매크로 Height `1000`.
- 높이가 이상하면 페이지를 고치기 전에 **실제 host 부터 본다**. `getConfluencePage` (`contentFormat:"adf"`) 로 extension node 의 `parameters`(`htmlHeight` 등)를 확인한다. host 동작을 그럴듯한 가정으로 메우지 않는다.

## 변환 — `scripts/embed.py`

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/embed.py" page.html            # → page.confluence.html, page.csp-host.html
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/embed.py" page.html --out x.html
```

스크립트가 하는 일은 다음과 같다.

1. `<script src="https://…">` 를 내려받아(`~/.cache/ikken/` 캐시) **inline classic script** 로 바꾼다.
   `type="module"`, importmap, 동적 `import(` 이 있으면 실패한다. Confluence CSP 는 `blob:`·`data:` 모듈과 importmap 을 모두 막고, 빈 화면으로 조용히 실패한다.
2. 외부 stylesheet 를 처리한다. Google Fonts `<link>` 는 지운다(시스템 글꼴로 대체). 그 밖의 CSS(KaTeX 등)는 인라인 `<style>` 로 넣는다. CSS 안의 `url(…)` 폰트는 경고만 낸다.
3. `<script type="application/json" id="…">` 데이터 블록을 gzip+base64 로 압축한다(`data-encoding="gzip-base64"`). 골격의 `loadData()` 가 `DecompressionStream` 으로 푼다(인라인 스크립트라 CSP 를 통과한다).
4. embed 런타임을 주입한다(아래).
5. 크기를 보고한다. **2 MB 이상이면 실패**로 처리한다(2.9 MB 는 "Can't save changes" 로 저장되지 않았고, 2.0 MB 는 저장된 선례가 있다). 줄이는 순서: 좌표 반올림 → 샘플 축소 → 쓰지 않는 라이브러리 제거. three.js 자체(약 650 KB)는 압축할 수 없다(eval/blob 이 막혀 있다).
6. 점검용 `page.csp-host.html` 을 만든다. 엄격한 CSP meta 를 단 host 안의 `srcdoc` iframe(폭 760, 높이 미지정 = 150)으로 실제 매크로 상황을 재현한다.

### 데이터는 `loadData()` 로만 읽는다

- 페이지 코드는 데이터 블록을 **반드시 골격의 `loadData(id)`** 로 읽는다. `JSON.parse(el.textContent)` 로 직접 읽으면 변환본(gzip+base64)에서 예외가 나고 iframe 안이 빈 화면이 된다 (2026-10-14 신호등 상태 임베드 블록 — 일반 버전은 정상이고 Confluence 버전만 비어 있었다). 직접 쓴 코드도 마찬가지이며, 초기 렌더는 `loadData(...).then(...)` 뒤에 한다.

### 임베드 블록 — `data-block` + `embed.py --block`

- 블록이 될 요소에 `data-block="<이름>"` 을 단다. `embed.py page.html --block <이름> --measure [--click <선택자>]` 가 `page.<이름>.confluence.html` 을 만든다. 런타임이 그 요소만 남기고(조상의 형제를 숨김, `position:fixed` 인 tooltip · lightbox 는 남김) `html.ikblock` 을 붙여 문서를 내용 높이 그대로 둔다(안쪽 스크롤 없음).
- `--measure` 는 엄격 CSP srcdoc iframe 으로 폭 **680 · 760 · 1000 · 1400** 에서 높이를 재 `htmlHeight` 권장값(최댓값 + 4)을 내고, 그 높이에서 페이지 · 요소 어디에도 세로 스크롤이 없는지 본다(`ok`). 이 값을 매크로 높이로 쓴다.
- 원본만 고치고 블록은 다시 생성한다 — 블록 파일을 따로 편집하지 않는다. 블록에 필요 없는 무거운 데이터(사진 등)는 뺀다.
- 한 블록은 한 화면 장면이다(`style.md` 레이아웃 — QHD 1300 이하). 좁은 세 칸보다 두 줄(그림 한 줄 + 조작·결과 한 줄)이 공간을 잘 쓰는 경우가 많다. 그림 높이는 `max-height` 로 묶는다.

### 그림은 잘리지 않게 — 모자라면 탭으로

- embed 에서 **그림 패널은 iframe 높이 안에 잘리거나 내부 스크롤 없이 다 보여야 한다**. 내부 스크롤은 설명 카드·긴 목록·기록 표에만 허용한다.
- 그림 패널이 둘 이상이면 embed 에서는 쌓지 말고 **탭으로 하나씩** 보여 주고, 고른 패널이 남은 높이 전부를 쓰게 한다. 일반 버전은 그대로 쌓는다.
- 폭이 좁아(900 미만, Confluence 고정 폭 본문 760) 그림과 설명 카드가 함께 들어가지 않으면 **설명 카드도 탭 하나로** 돌린다.
  - 조작부는 항상 맨 위에 보인다.
  - 조작부 아래에 현재 단계 제목 한 줄을 둔다.
- 이유: HD맵 속성 확장 임베드에서 760 폭일 때 그림 두 패널과 카드가 한 열에 쌓여 각 그림이 약 215 px 만 보였다 (2026-10-21 "도식 영역이 부족해서 제대로 보여지지 않고 있어").
- 점검: `check.py <page>.csp-host.html` 이 폭마다 보이는 `.stage` 의 `scrollHeight ≤ clientHeight` 를 본다(`verify.md`). 탭이 있으면 탭마다, 단계마다 확인한다.

## embed 런타임 (주입되는 동작)

- **자동 embed 모드**: iframe 안이면 `<html class="embed">` 가 붙는다. `?embed=0|1` 로 강제할 수 있고, `?theme=light|dark` 를 지원한다.
- **높이**: host 가 높이를 주지 않았다는 것이 **확실할 때만** 높이를 차지한다. 조건은 same-origin `frameElement` 가 있고 높이가 160 이하(CSS 기본값 150 이 그 신호)일 때다. 이때 `frameElement.style.height = 1000px` (400–1200 범위) 로 둔다.
  host 가 일부러 준 높이는 존중한다. 끝내 낮으면 위쪽에 "Height 1000 으로 설정하세요" 안내 줄을 띄운다.
- **블록 모드**(`--block`, `html.ikblock`) — 블로그 · 페이지의 기본: 문서 높이 = 내용 높이, 안쪽 스크롤 없음, 높이는 매크로 `htmlHeight`(잰 값)가 준다. 아래 두 항목(페이지 전체 임베드용)은 적용하지 않는다. 블록 CSS 도 `vh` · `innerHeight` 로 크기를 정하지 않는다(내용 높이가 iframe 높이에 물리지 않게).
- **스크롤하지 않는다** (페이지 전체 임베드): embed 모드에서 페이지 전체는 주어진 높이에 맞추고, 길어지는 영역(side 카드, aside)만 내부 스크롤한다. `min-height` 바닥값을 두지 않는다. 바닥값이 있으면 짧은 host 에서 스크롤이 생긴다.
- **문서 높이는 iframe 높이로 고정한다 — 내용이 정하게 두지 않는다**: `html.embed, html.embed body{height:100%; overflow:hidden}` + 바깥 컨테이너 `height:100%` 의 flex/grid 로, 그림은 남는 높이를 `flex:1; min-height:0` 으로 채운다. 크기를 `vh` · `innerHeight` 로 계산하지 않는다.
  - 이유: 문서 높이는 내용으로, 그림 크기는 `calc(100vh − …)` 로 정한 블록이 Confluence 에서 떨렸다 — host 가 iframe 높이를 내용에 맞추면 높이 → 그림 크기 → 내용 높이 → 높이로 물려 돈다(재현: 809 → 470 px 로 계속 줄어듦) (2026-10-26 ego_lane Viterbi 사례 블록 "지터링 현상"). 높이를 고정한 command.driver 블록은 같은 매크로에서 멀쩡했다.
  - 점검: iframe 높이를 안쪽 `body.scrollHeight` 에 0.1 초마다 맞추는 host 로 열어 높이가 한 값에 머무는지 본다(`check.py` 의 `autoheight`).
- **패널**: 기본으로 열려 있다. 열리면 오른쪽 세로 전부를 차지하고 그림은 남은 폭으로 줄어든다. 그림 위에 띄워 가리지 않는다. 닫으면 그림이 폭 전부를 쓴다.
  - 높이가 모자라면(430 미만) 기본으로 접고, 크기가 바뀌면 다시 판단한다. 사용자가 직접 여닫은 뒤에는 건드리지 않는다.
  - 폭이 900 미만이면 접어서 감추지 않는다(런타임이 `nopanel` 을 붙여도 템플릿 CSS 가 되살린다). 대신 `[조작부 / 그림 / 카드]` 로 쌓고 행 높이를 비율로 고정하거나, 위 「그림은 잘리지 않게」대로 탭으로 돌린다.
  - 조작부는 패널을 닫아도 남는다.
- **전체화면** 버튼은 `document.fullscreenEnabled` 일 때만 보인다. 테마 버튼과 **한 상자**로 붙인다 — 따로 떨어진 버튼 두 개로 두지 않는다.
  - 런타임이 테마 버튼 자리에 묶음(`#ikbar`)을 두고 `[테마 | 전체화면]` 순서로 넣는다. 가운데 모서리는 각지게, 맞닿는 테두리는 한 줄(구분선)만 남긴다.
  - 모양은 테마 버튼 것을 그대로 쓴다(같은 class, `#theme` CSS 규칙을 `#ikfs` 로 복사). 머리말 오른쪽 여백은 버튼 한 칸만큼 늘린다.
  - 테마 버튼이 없는 페이지에서만 HUD 끝에 둔다.
  - 이유: "theme과 full screen 버튼을 독립 버튼으로 두지 말고 하나의 박스 안에 붙여서 배치해줘" (2026-10-21) — 전에는 테마 버튼 오른쪽에 6px 띄운 별도 버튼이었다.

템플릿은 `html.embed` 클래스에 반응하는 CSS 를 이미 갖고 있다. 새 레이아웃을 만들면 그 규칙을 함께 맞춘다.

## 블로그 · 페이지 본문

- 요약 · 입력 · 점검처럼 **bullet 몇 개로 설명하는 절은 Confluence 패널 매크로**에 넣어 본문과 구분한다 — 요약 · 입력은 `info`, 정해 주셔야 할 것(결정 항목)은 `note`, 주의는 `warning`. storage: `<ac:structured-macro ac:name="info"><ac:rich-text-body>…</ac:rich-text-body></ac:structured-macro>`. 표 · 긴 문단 · 절차 번호 목록은 패널 밖에 둔다.
  - 이유: (2026-12-08 "요약, 입력처럼 몇 가지 bullet으로 설명을 하는 경우에는 info 패널 등을 사용하여 가독성을 높여")
- 임베드 블록은 그 블록이 설명하는 절 바로 아래에 둔다(블록 하나 = 매크로 하나, 위 「붙이는 곳」).

## 블로그·페이지에 자동으로 넣기 (API)

- 매크로("HTML & Iframe Embed", extension key `…/static/html-macro`)는 storage 에 `<ac:adf-extension>` 으로 저장된다. **새로 만들지 말고 같은 스페이스의 기존 글에서 이 블록을 복제**해 바꾼다:
  `guest-params` 의 `body` = JSON `{"htmlCode": <변환본 원문>, "htmlHeight": "<--measure 권장값>"}`(HTML escape; 페이지 전체 임베드면 "1000"), `search-text`, `local-id`(새 uuid, node·fallback 둘 다), `extension-data.content` 의 글 id · version, `measured-height` 는 지운다.
- 순서: 본문만으로 글 생성 → id 를 받아 매크로를 넣어 version 2 로 갱신 → 첨부(이미지)는 글 id 로 올린다.
- 올린 뒤 `body-format=atlas_doc_format` 으로 다시 읽어 extension 마다 `htmlCode` 가 그 블록 변환본과 **완전히 같은지**, `htmlHeight` 가 잰 값인지 확인한다. 로그인 화면 확인은 사용자에게 부탁한다.

## 점검

- `page.csp-host.html` 을 chrome-devtools 로 열고(`file://`), iframe 안이 빈 화면이 아닌지, 콘솔에 CSP 위반이 없는지 확인한다.
  스크린샷을 760 폭과 좁은 폭(600)에서 찍는다.
- embed 를 건드린 변경은 일반 버전과 embed 버전을 **둘 다** 점검한다.
- 보이는 것을 확인한다. 클래스나 플래그를 보지 말고 `getBoundingClientRect()` 로 화면 안에 있는지, 크기가 맞는지 확인한다.
- 일반 버전과 Confluence 버전을 따로 관리하지 않는다. 원본(`page.html`)만 고치고 변환을 다시 돌린다. 옛 `.confluence.html` 이 남아 있으면 지운다(오래된 산출물이 붙여 넣어지는 사고가 있었다).
