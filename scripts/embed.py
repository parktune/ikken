"""ikken HTML → Confluence 임베드 버전 변환.

    python3 embed.py page.html [--out page.confluence.html] [--no-host] [--max-mb 2.0]

근거: profiles/default/guide/confluence.md.
- <script src="https://…"> 를 내려받아 inline classic script 로 (캐시 ~/.cache/ikken/cdn)
- type="module" · importmap · 동적 import( 가 있으면 실패 — Confluence CSP 가 막는다
- Google Fonts <link> 제거, 그 밖의 외부 CSS 는 inline <style>
- <script type="application/json" id=…> 데이터 → gzip+base64 (loadData() 가 DecompressionStream 으로 푼다)
- embed 런타임 주입: iframe 자동 감지 · ?embed=0|1 · ?theme= · 150px 높이 판정 · fullscreen(테마 버튼과 한 상자) · 패널 기본 열림/좁으면 접기
- 2 MB 이상이면 실패(종료 코드 1)
- 점검용 page.csp-host.html: 엄격한 CSP meta + srcdoc iframe(폭 760, 높이 미지정)
표준 라이브러리만 쓴다.
"""
import argparse
import base64
import gzip
import hashlib
import html
import json
import re
import sys
import urllib.request
from pathlib import Path

CACHE = Path.home() / ".cache" / "ikken" / "cdn"

RUNTIME = r"""
(function(){
  /* ikken embed runtime — profiles/default/guide/confluence.md */
  var q = new URLSearchParams(location.search), root = document.documentElement;
  var inFrame = false; try { inFrame = window.self !== window.top; } catch (e) { inFrame = true; }
  var em = q.get('embed'); var on = em === '1' ? true : em === '0' ? false : inFrame;
  if (!on) return;
  root.classList.add('embed');
  /* 블록 모드 (embed.py --block NAME): data-block=NAME 요소만 남기고, 문서는 내용 높이 그대로 — 안쪽 스크롤 없음.
     매크로 높이는 embed.py --measure 가 잰 값으로 준다 (guide/confluence.md 「임베드 블록」) */
  var BLK = window.IKKEN_BLOCK || null;
  if (BLK) {
    root.classList.add('ikblock');
    var bst = document.createElement('style');
    bst.textContent = 'html.ikblock,html.ikblock body{height:auto!important;overflow:visible!important}' +
      'html.ikblock .wrap,html.ikblock main,html.ikblock #app{height:auto!important;overflow:visible!important;max-width:none!important}' +
      'html.ikblock body{padding:0!important} html.ikblock .wrap{padding:4px 6px!important}';
    document.head.appendChild(bst);
    addEventListener('DOMContentLoaded', function(){
      var el = document.querySelector('[data-block="' + BLK + '"]'); if (!el) return;
      for (var n = el; n && n !== document.body; n = n.parentElement) {
        var sib = n.parentElement ? n.parentElement.children : [];
        for (var i = 0; i < sib.length; i++) {
          var c = sib[i];
          if (c === n || /^(SCRIPT|STYLE|TEMPLATE)$/.test(c.tagName)) continue;
          var pos = getComputedStyle(c).position;
          if (pos === 'fixed') continue;          /* tooltip · lightbox 같은 떠 있는 요소는 남긴다 */
          c.style.display = 'none';
        }
        if (n.parentElement && n.parentElement !== document.body) { n.parentElement.style.margin = '0'; }
      }
      el.style.marginTop = '0';
    });
    /* same-origin host 면 iframe 높이를 내용에 맞춘다 (Confluence 는 cross-origin — 매크로 높이로 준다) */
    var fe0 = null; try { fe0 = window.frameElement; } catch (e) {}
    if (fe0) addEventListener('load', function(){ fe0.style.height = document.documentElement.scrollHeight + 'px'; });
    return;
  }
  var th = q.get('theme'); if (th === 'light' || th === 'dark') root.setAttribute('data-theme', th);
  /* 높이: host 가 높이를 안 준 것이 확실할 때만 (same-origin frameElement, 높이 ≤ 160 — CSS 기본 150 이 신호) */
  var fe = null; try { fe = window.frameElement; } catch (e) {}
  function claim(){
    if (fe && fe.getBoundingClientRect().height <= 160) {
      var want = Math.max(400, Math.min(1200, 1000));
      fe.style.height = want + 'px';
    }
  }
  claim();
  function hint(){
    var low = innerHeight < 300, el = document.getElementById('ikken-hgt');
    if (low && !el) {
      el = document.createElement('div'); el.id = 'ikken-hgt';
      el.textContent = 'Macro height is too low — set Height to 1000';
      el.style.cssText = 'position:fixed;left:0;right:0;top:0;z-index:99;background:#2b2418;color:#ffd08a;font:12px/18px system-ui,sans-serif;padding:2px 8px;text-align:center;border-bottom:1px solid #5a4a22';
      document.body.appendChild(el);
    } else if (!low && el) el.remove();
  }
  /* 패널: 기본 열림. 자리가 모자라면(900×430 미만) 접고, 크기가 바뀌면 다시 판단. 사용자가 직접 여닫으면 손대지 않음 */
  var touched = false;
  function room(){ return innerWidth >= 900 && innerHeight >= 430; }
  function panel(){
    if (touched) return;
    var host = document.querySelector('#layout,#main'); if (!host) return;
    host.classList.toggle('nopanel', !room());
    dispatchEvent(new Event('resize'));
  }
  addEventListener('DOMContentLoaded', function(){
    hint(); panel();
    var b = document.getElementById('panel') || document.getElementById('b-panel');
    if (b) b.addEventListener('click', function(){ touched = true; }, true);
    if (document.fullscreenEnabled) {
      /* 전체화면 버튼은 테마 버튼과 한 상자로 붙인다 — 테마 버튼 자리에 묶음(#ikbar)을 두고 [테마 | 전체화면] 순서,
         가운데 모서리는 각지게, 맞닿는 테두리는 한 줄만. 모양은 테마 버튼 것(#theme 규칙 복사 + 같은 class) */
      var f = document.createElement('button'); f.title = 'Fullscreen'; f.setAttribute('aria-label', 'Fullscreen');
      f.innerHTML = '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M2 6V2h4M10 2h4v4M14 10v4h-4M6 14H2v-4"/></svg>';
      f.onclick = function(){ document.fullscreenElement ? document.exitFullscreen() : root.requestFullscreen(); };
      var th = document.getElementById('theme');
      if (th) {
        f.id = 'ikfs'; f.className = th.className;
        var css = '';
        try {
          for (var i = 0; i < document.styleSheets.length; i++) {
            var rules = document.styleSheets[i].cssRules || [];
            for (var j = 0; j < rules.length; j++) {
              var r = rules[j];
              if (r.selectorText && /#theme\b/.test(r.selectorText)) css += r.cssText.replace(/#theme\b/g, '#ikfs') + '\n';
              else if (r.cssRules && r.media) {   // @media 안의 #theme 규칙도
                var inner = '';
                for (var k = 0; k < r.cssRules.length; k++) if (r.cssRules[k].selectorText && /#theme\b/.test(r.cssRules[k].selectorText)) inner += r.cssRules[k].cssText.replace(/#theme\b/g, '#ikfs');
                if (inner) css += '@media ' + r.media.mediaText + '{' + inner + '}\n';
              }
            }
          }
        } catch (e) {}
        var cs = getComputedStyle(th), w = th.getBoundingClientRect().width || 34;
        var bar = document.createElement('span'); bar.id = 'ikbar';
        bar.style.cssText = 'display:inline-flex;align-items:stretch;z-index:5;flex:0 0 auto';
        if (cs.position === 'absolute' || cs.position === 'fixed') {
          bar.style.position = cs.position; bar.style.top = cs.top; bar.style.right = cs.right;
          var par = th.parentElement;
          if (par && par.tagName === 'HEADER') par.style.paddingRight = ((parseFloat(getComputedStyle(par).paddingRight) || 0) + w) + 'px';
        }
        css += '#ikbar>button{position:static!important;margin:0!important;top:auto!important;right:auto!important}' +
               '#ikbar>#theme{border-top-right-radius:0!important;border-bottom-right-radius:0!important}' +
               '#ikbar>#ikfs{border-top-left-radius:0!important;border-bottom-left-radius:0!important;border-left-width:0!important}';
        var st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
        th.parentNode.insertBefore(bar, th); bar.appendChild(th); bar.appendChild(f);
      } else {
        var hud = document.querySelector('.hud') || document.querySelector('header');
        if (hud) {
          if (hud.classList.contains('hud')) hud.appendChild(f);
          else { f.className = 'icon'; f.style.cssText = 'position:absolute;top:8px;right:16px'; hud.appendChild(f); }
        }
      }
    }
  });
  addEventListener('resize', function(){ hint(); });
  var rt; addEventListener('resize', function(e){ if (!e.isTrusted) return; clearTimeout(rt); rt = setTimeout(panel, 120); });
})();
"""

CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
       "img-src data:; font-src data:; connect-src 'none'")


def fetch(url):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / (hashlib.sha1(url.encode()).hexdigest()[:16] + "_" + url.rsplit("/", 1)[-1])
    if not f.exists():
        req = urllib.request.Request(url, headers={"User-Agent": "ikken-embed"})
        with urllib.request.urlopen(req, timeout=60) as r:
            f.write_bytes(r.read())
    return f.read_text(encoding="utf-8")


def measure(out, widths=(680, 760, 1000, 1400), clicks=()):
    """srcdoc iframe(엄격 CSP) 안에서 폭마다 문서 높이를 잰다 → 매크로 높이 권장값 = 최댓값 + 4.
    그 높이로 다시 열어 안쪽에 스크롤이 생기지 않는지(scrollHeight ≤ clientHeight)도 본다."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"ok": False, "error": "playwright 없음 — playwright 가 있는 python 으로 실행하세요"}
    doc = out.read_text(encoding="utf-8")
    host = lambda w, h: (f'<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{CSP}">'
                         f'<style>body{{margin:0}} iframe{{border:0;display:block;width:{w}px;height:{h}px}}</style></head>'
                         f'<body><iframe srcdoc="{html.escape(doc, quote=True)}"></iframe></body></html>')
    res = {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000})
        for w in widths:
            pg.set_content(host(w, 400)); pg.wait_for_timeout(1200)
            fr = pg.frames[1]
            H = "() => Math.ceil(Math.max(document.documentElement.scrollHeight, document.body.scrollHeight))"
            hs = [fr.evaluate(H)]
            for sel in clicks:                     # 상태마다 높이가 다르면 가장 큰 것 (단계 · 사례 선택)
                for i in range(fr.locator(sel).count()):
                    try:
                        fr.locator(sel).nth(i).click(timeout=2000); pg.wait_for_timeout(120); hs.append(fr.evaluate(H))
                    except Exception:
                        pass
            res[w] = max(hs)
        rec = max(res.values()) + 4
        scroll = {}
        for w in widths:
            pg.set_content(host(w, rec)); pg.wait_for_timeout(1200)
            fr = pg.frames[1]
            scroll[w] = fr.evaluate("() => { const e = document.scrollingElement; const inner = [...document.querySelectorAll('*')].filter(x => { const c = getComputedStyle(x); return /(auto|scroll)/.test(c.overflowY) && x.scrollHeight > x.clientHeight + 1 && x.clientHeight > 0; }).map(x => x.className || x.tagName); return {page: e.scrollHeight > e.clientHeight + 1, inner: inner.slice(0, 5)}; }")
        b.close()
    ok = all(not v["page"] and not v["inner"] for v in scroll.values())
    return {"heights": res, "htmlHeight": rec, "scroll_at_htmlHeight": scroll, "ok": ok}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("html")
    ap.add_argument("--out")
    ap.add_argument("--no-host", action="store_true", help="CSP 점검용 host 페이지를 만들지 않음")
    ap.add_argument("--max-mb", type=float, default=2.0)
    ap.add_argument("--block", help="data-block 이름 — 그 요소만 남긴 블록 버전 (<stem>.<block>.confluence.html)")
    ap.add_argument("--measure", action="store_true", help="playwright 로 폭 680 · 760 · 1000 · 1400 에서 문서 높이를 재 매크로 높이(htmlHeight)를 권한다")
    ap.add_argument("--click", action="append", default=[], help="--measure 때 이 선택자에 걸리는 요소를 하나씩 눌러 가며 가장 큰 높이를 잰다 (단계 버튼 · 사례 선택 등, 여러 번 가능)")
    a = ap.parse_args()

    src = Path(a.html).resolve()
    s = src.read_text(encoding="utf-8")
    log = {"page": str(src), "inlined": [], "removed": [], "warnings": []}

    # 1. 모듈 로더 금지
    bad = []
    if re.search(r'<script[^>]*type=["\']module["\']', s): bad.append('type="module"')
    if re.search(r'<script[^>]*type=["\']importmap["\']', s): bad.append("importmap")
    if re.search(r'\bimport\s*\(', s): bad.append("dynamic import(")
    if bad:
        print(json.dumps({"ok": False, "error": "Confluence CSP 에서 막히는 모듈 로딩: " + ", ".join(bad) +
                          " — profiles/default/guide/style.md 「라이브러리」의 classic(UMD) 빌드로 바꾸세요."}, ensure_ascii=False))
        sys.exit(1)

    # 2. 외부 script → inline
    def rep_script(m):
        url = m.group(2)
        code = fetch(url).replace("</script", "<\\/script")
        log["inlined"].append({"url": url, "kb": round(len(code.encode()) / 1024)})
        return f"<script>/* {url} */\n{code}\n</script>"
    s = re.sub(r'<script([^>]*?)\ssrc=["\'](https?://[^"\']+)["\']([^>]*)>\s*</script>', rep_script, s)

    # 3. stylesheet: Google Fonts 제거, 그 밖은 inline
    def rep_link(m):
        tag = m.group(0)
        href = re.search(r'href=["\']([^"\']+)["\']', tag)
        if "fonts.googleapis.com" in tag or "fonts.gstatic.com" in tag:
            log["removed"].append(href.group(1) if href else tag[:60])
            return ""
        if 'rel="stylesheet"' in tag or "rel='stylesheet'" in tag:
            url = href.group(1)
            if url.startswith("http"):
                code = fetch(url)
                if re.search(r"url\((?!['\"]?data:)", code):
                    log["warnings"].append(f"{url}: CSS 안의 url(…) 리소스(폰트 등)는 CSP 에서 막힙니다 — 시스템 글꼴로 대체됨")
                log["inlined"].append({"url": url, "kb": round(len(code.encode()) / 1024)})
                return f"<style>/* {url} */\n{code}\n</style>"
        return tag
    s = re.sub(r"<link\b[^>]*>", rep_link, s)

    # 4. JSON 데이터 → gzip+base64
    def rep_data(m):
        attrs, body = m.group(1), m.group(2)
        raw = body.strip().encode()
        if len(raw) < 2048:
            return m.group(0)
        b64 = base64.b64encode(gzip.compress(raw, 9)).decode()
        attrs2 = attrs.replace('type="application/json"', 'type="application/octet-stream" data-encoding="gzip-base64"')
        log.setdefault("data", []).append({"kb_before": round(len(raw) / 1024), "kb_after": round(len(b64) / 1024)})
        return f"<script{attrs2}>{b64}</script>"
    s = re.sub(r'<script(\s[^>]*type="application/json"[^>]*)>(.*?)</script>', rep_data, s, flags=re.S)
    if "data-encoding=\"gzip-base64\"" in s and "DecompressionStream" not in s:
        log["warnings"].append("데이터를 압축했지만 페이지에 loadData()(DecompressionStream) 가 없습니다 — 템플릿의 loadData 를 쓰세요")

    # 4b. 임베드 화면 문구는 영어만 (guide/confluence.md) — 주석·데이터 블록을 뺀 나머지에 한글이 있으면 경고
    vis = re.sub(r'<script[^>]*type="application/(?:json|octet-stream)"[^>]*>.*?</script>', "", s, flags=re.S)
    vis = re.sub(r"<!--.*?-->|/\*.*?\*/", "", vis, flags=re.S)
    vis = re.sub(r"(?m)^\s*//.*$|(?<=[;{}),\s])//[^\n'\"`]*$", "", vis)
    ko = [ln.strip()[:80] for ln in vis.splitlines() if re.search(r"[\uac00-\ud7a3]", ln)]
    if ko:
        log["warnings"].append(f"한글 문구 {len(ko)} 줄 — Confluence 임베드는 영어만 씁니다. 예: " + " | ".join(ko[:3]))
    if re.search(r'<html[^>]*lang="ko"', s):
        s = re.sub(r'(<html[^>]*)lang="ko"', r'\1lang="en"', s, count=1)

    # 5. embed 런타임 — <head> 맨 앞(스타일 적용 전에 html.embed 가 붙도록)
    pre = f"window.IKKEN_BLOCK={json.dumps(a.block)};\n" if a.block else ""
    if a.block and f'data-block="{a.block}"' not in s:
        print(json.dumps({"ok": False, "error": f'data-block="{a.block}" 요소가 페이지에 없습니다'}, ensure_ascii=False)); sys.exit(1)
    s = re.sub(r"(<head[^>]*>)", lambda m: m.group(1) + "\n<script>" + pre + RUNTIME + "</script>", s, count=1)

    stem = src.stem + (f".{a.block}" if a.block else "")
    out = Path(a.out) if a.out else src.with_name(stem + ".confluence.html")
    out.write_text(s, encoding="utf-8")
    mb = out.stat().st_size / 1024 / 1024
    log["out"] = str(out)
    log["mb"] = round(mb, 2)

    # 6. CSP host
    if not a.no_host:
        host = out.with_name(stem + ".csp-host.html")
        host.write_text(f"""<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<title>CSP host · {html.escape(src.name)}</title>
<style>body{{margin:0;padding:16px;background:#f4f5f7;font:13px system-ui}} .page{{box-sizing:border-box;width:760px;max-width:100%;background:#fff;border:1px solid #ddd;padding:12px}} iframe{{border:1px solid #bbb;width:100%;display:block}}</style>
</head><body><div class="page"><p>Confluence 재현: CSP <code>{html.escape(CSP)}</code> · iframe 높이 미지정(150)</p>
<iframe srcdoc="{html.escape(s, quote=True)}"></iframe></div></body></html>""", encoding="utf-8")
        log["csp_host"] = str(host)

    if a.measure:
        log["measure"] = measure(out, clicks=a.click)
    log["ok"] = mb < a.max_mb and (not a.measure or log["measure"].get("ok", False))
    if not log["ok"]:
        log["error"] = f"{mb:.2f} MB ≥ {a.max_mb} MB — Confluence 가 저장하지 못합니다. 좌표 반올림 → 샘플 축소 → 라이브러리 제거 순으로 줄이세요."
    print(json.dumps(log, ensure_ascii=False, indent=1))
    sys.exit(0 if log["ok"] else 1)


if __name__ == "__main__":
    main()
