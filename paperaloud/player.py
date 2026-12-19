"""A self-contained HTML reader that speaks the paper in the browser.

The page holds the whole paper (and its figure images, for PDF input) in one
file. It reads aloud with the browser's built-in voices, highlights the
sentence being spoken, and lets you tap any sentence to start from there.
Nothing is sent anywhere: speech is produced on the device.
"""
from __future__ import annotations

import base64
import html
import io
import json
import re

from .clean import speechify, tidy
from .model import Paper
from .render import RenderOptions, Script, build_script

_ABBREV = (r"(?:et al|e\.g|i\.e|vs|cf|Fig|Figs|Eq|Eqs|Ref|Refs|Dr|Prof|Mr|Ms|Mrs|St|No|Nos|approx|ca|"
           r"sp|spp|var|subsp|Inc|Ltd|Co|Jr|Sr|al)")
_SPLIT = re.compile(r"(?<=[.!?])[\"”’)\]]*\s+(?=[A-Z0-9“\"(\[])")


def sentences(text: str) -> list[str]:
    """Split a paragraph into sentences without breaking at 'et al.', 'Fig.', initials or decimals."""
    out, start = [], 0
    for m in _SPLIT.finditer(text):
        head = text[start:m.start() + 1]
        if re.search(rf"\b{_ABBREV}\.$", head) or re.search(r"\b[A-Z]\.$", head) \
                or re.search(r"\(\s*[A-Za-z]\.$", head):
            continue
        piece = text[start:m.end()].strip()
        if len(piece) < 25 and out:          # too short to stand alone ("Yes.")
            out[-1] += " " + piece
        else:
            out.append(piece)
        start = m.end()
    tail = text[start:].strip()
    if tail:
        if len(tail) < 25 and out:
            out[-1] += " " + tail
        else:
            out.append(tail)
    return out


def figure_jpeg(pdf_path: str, fig, dpi: int = 100, max_px: int = 1100) -> str | None:
    """A figure (or its page) as a base64 JPEG, or None if it cannot be drawn."""
    if fig.page is None:
        return None
    try:
        import pdfplumber
        with pdfplumber.open(pdf_path) as pdf:
            page = pdf.pages[fig.page]
            if fig.bbox:
                x0, t, x1, b = fig.bbox
                page = page.crop((max(0, x0 - 8), max(0, t - 8),
                                  min(page.width, x1 + 8), min(page.height, b + 8)))
            img = page.to_image(resolution=dpi).original.convert("RGB")
            img.thumbnail((max_px, max_px))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=72)
            return base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return None


def build_blocks(paper: Paper, opts: RenderOptions, pdf_path: str | None = None,
                 images: bool = True, pronounce: dict | None | bool = None) -> list[dict]:
    """``pronounce``: the reader's own term list (a dict), None for the built-in list only,
    or False to hand the browser's voice the text as written."""
    from .pronounce import paper_abbreviations, spoken
    abbr = {} if pronounce is False else paper_abbreviations(paper)
    say = (lambda t: t) if pronounce is False else (lambda t: spoken(t, pronounce or {}, abbreviations=abbr))
    display_opts = RenderOptions(**{**opts.__dict__, "speech": False})
    sc: Script = build_script(paper, display_opts)
    figs = {f.label: f for f in paper.figures}
    blocks = []
    for b in sc.blocks:
        text = b.text
        label = b.label
        if b.kind == "figure":
            label, _, text = b.text.partition(". ")
        parts = sentences(text) if b.kind in ("text", "figure", "note") else [text]
        item = {"k": b.kind, "s": [[p, say(tidy(speechify(p)))] for p in parts if p.strip()]}
        if label:
            item["label"] = label
        if b.kind == "figure" and images and pdf_path and label in figs:
            data = figure_jpeg(pdf_path, figs[label])
            if data:
                item["img"] = data
        if item["s"] or item.get("img"):
            blocks.append(item)
    return blocks


def to_html(paper: Paper, opts: RenderOptions | None = None, pdf_path: str | None = None,
            images: bool = True, pronounce: dict | None | bool = None) -> str:
    opts = opts or RenderOptions()
    blocks = build_blocks(paper, opts, pdf_path, images, pronounce)
    data = json.dumps({"title": paper.title, "doi": paper.doi, "note": opts.note_label,
                       "blocks": blocks}, ensure_ascii=False).replace("</", "<\\/")
    return _PAGE.replace("__TITLE__", html.escape(paper.title or "Paper")).replace("__DATA__", data)


_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="generator" content="paperaloud reader">
<title>__TITLE__</title>
<style>
:root{--bg:#faf8f5;--fg:#1d1b19;--muted:#6b655e;--line:#e3ded6;--accent:#b4521a;--hl:#ffe9a8;--note:#eef3f0;--noteline:#3f7a63;--bar:#fffdfa}
@media (prefers-color-scheme:dark){:root{--bg:#161514;--fg:#ece7e0;--muted:#a39b91;--line:#2e2b28;--accent:#f0a36b;--hl:#5a4a16;--note:#1c2622;--noteline:#6fb89a;--bar:#1e1c1a}}
*{box-sizing:border-box}
html{scroll-padding-top:16px;scroll-padding-bottom:190px}
body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.62 Georgia,"Iowan Old Style","Times New Roman",serif;-webkit-text-size-adjust:100%}
main{max-width:720px;margin:0 auto;padding:20px 18px 230px}
h1{font-size:1.55rem;line-height:1.25;margin:.4em 0 .3em}
h2{font:600 1.12rem/1.3 system-ui,-apple-system,"Segoe UI",sans-serif;margin:2.1em 0 .5em;padding-top:.7em;border-top:1px solid var(--line);color:var(--accent)}
h3{font:600 1rem/1.35 system-ui,-apple-system,"Segoe UI",sans-serif;margin:1.6em 0 .3em}
p{margin:.75em 0}
.meta{color:var(--muted);font-style:italic}
.s{cursor:pointer;border-radius:3px;-webkit-box-decoration-break:clone;box-decoration-break:clone}
.s.on{background:var(--hl)}
figure{margin:1.3em 0;padding:12px 14px;border:1px solid var(--line);border-radius:10px;background:var(--bar)}
figure img{display:block;max-width:100%;height:auto;margin:0 auto 10px;border-radius:4px;background:#fff}
figcaption{font-size:.93rem;line-height:1.5}
figcaption b,.note b{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;font-size:.8rem;letter-spacing:.03em;text-transform:uppercase}
.note{margin:1em 0;padding:10px 14px;border-left:3px solid var(--noteline);background:var(--note);border-radius:0 8px 8px 0;font-size:.95rem}
.note b{color:var(--noteline);display:block;margin-bottom:2px}
.off{display:none}
#bar{position:fixed;left:0;right:0;bottom:0;background:var(--bar);border-top:1px solid var(--line);padding:8px 12px calc(10px + env(safe-area-inset-bottom));font:14px system-ui,-apple-system,"Segoe UI",sans-serif;box-shadow:0 -6px 20px rgba(0,0,0,.08)}
#bar .in{max-width:720px;margin:0 auto}
#now{color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-bottom:6px;font-size:13px}
#prog{height:4px;background:var(--line);border-radius:2px;margin-bottom:8px;overflow:hidden}
#prog i{display:block;height:100%;width:0;background:var(--accent)}
.row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
button,select{font:inherit;color:var(--fg);background:transparent;border:1px solid var(--line);border-radius:9px;padding:9px 12px;min-height:42px}
button:active{background:var(--line)}
#play{background:var(--accent);color:#fff;border-color:var(--accent);font-weight:600;min-width:86px}
#more{display:none;margin-top:8px;gap:10px 14px}
#more.open{display:flex}
#more label{display:flex;align-items:center;gap:6px}
#voice{max-width:230px}
#rate{width:120px}
.grow{flex:1}
#warn{background:#7a1f1f;color:#fff;padding:10px 14px;border-radius:8px;margin:12px 0;font:14px system-ui,sans-serif}
nav{font:14px system-ui,-apple-system,"Segoe UI",sans-serif;margin:14px 0 4px;padding:10px 14px;border:1px solid var(--line);border-radius:10px}
nav summary{cursor:pointer;color:var(--muted)}
nav a{display:block;color:var(--fg);text-decoration:none;padding:5px 0}
nav a.sub{padding-left:16px;color:var(--muted)}
</style>
</head>
<body>
<main id="main"></main>
<div id="bar"><div class="in">
  <div id="now">Tap Play, or tap any sentence to start there.</div>
  <div id="prog"><i></i></div>
  <div class="row">
    <button id="back" aria-label="Previous sentence">&#9664;&#9664;</button>
    <button id="play">Play</button>
    <button id="fwd" aria-label="Next sentence">&#9654;&#9654;</button>
    <button id="nextsec" aria-label="Next section">Next &sect;</button>
    <span class="grow"></span>
    <button id="opt" aria-expanded="false" aria-label="Options">&#8943;</button>
  </div>
  <div id="more" class="row">
    <label>Speed <input id="rate" type="range" min="0.7" max="2.4" step="0.05" value="1.1"><span id="ratev">1.1×</span></label>
    <select id="voice" aria-label="Voice"></select>
    <label><input type="checkbox" id="figs" checked> Figure descriptions</label>
    <label id="noteslab"><input type="checkbox" id="notes" checked> <span></span></label>
  </div>
</div></div>
<script id="data" type="application/json">__DATA__</script>
<script>
(function(){
var D=JSON.parse(document.getElementById('data').textContent),main=document.getElementById('main');
var Q=[],secs=[],synth=window.speechSynthesis,cur=-1,playing=false,token=0,voices=[];
var KEY='paperaloud:'+(D.doi||D.title||'').slice(0,80);
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e}
function load(k,d){try{var v=localStorage.getItem(KEY+':'+k);return v==null?d:v}catch(e){return d}}
function save(k,v){try{localStorage.setItem(KEY+':'+k,v)}catch(e){}}
function addS(parent,pair,kind,lead){var sp=el('span','s',pair[0]+' ');sp.dataset.i=Q.length;parent.appendChild(sp);
  Q.push({el:sp,say:(lead||'')+pair[1],kind:kind,words:pair[1].split(/\s+/).length})}
var nav=el('nav'),det=el('details'),sum=el('summary',null,'Sections');det.appendChild(sum);nav.appendChild(det);var navAt=null,hasNotes=false;
D.blocks.forEach(function(b,bi){
  var first=true;
  if(b.k==='title'){var h=el('h1');b.s.forEach(function(p){addS(h,p,'text')});main.appendChild(h);navAt=h}
  else if(b.k==='meta'){var m=el('p','meta');b.s.forEach(function(p){addS(m,p,'text')});main.appendChild(m);navAt=m}
  else if(b.k==='heading'||b.k==='subheading'){var hh=el(b.k==='heading'?'h2':'h3');hh.id='sec'+bi;
    b.s.forEach(function(p){addS(hh,p,'head',b.k==='heading'?'Section: ':'')});main.appendChild(hh);
    if(b.k==='heading')secs.push(Q.length-1);
    var a=el('a',b.k==='heading'?'':'sub',b.s[0][0]);a.href='#sec'+bi;a.dataset.i=Q.length-1;det.appendChild(a)}
  else if(b.k==='figure'){var f=el('figure');if(b.img){var im=el('img');im.src='data:image/jpeg;base64,'+b.img;im.alt=b.label||'Figure';im.loading='lazy';f.appendChild(im)}
    var c=el('figcaption');c.appendChild(el('b',null,(b.label||'Figure')+'. '));
    b.s.forEach(function(p){addS(c,p,'fig',first?'Figure description. '+(b.label||'')+'. ':'');first=false});f.appendChild(c);main.appendChild(f)}
  else if(b.k==='note'){hasNotes=true;var n=el('div','note');n.appendChild(el('b',null,D.note+(b.label?' · '+b.label:'')));
    b.s.forEach(function(p,i){addS(n,p,'note',first?D.note+'. ':'');first=false});main.appendChild(n)}
  else{var p=el('p');b.s.forEach(function(x){addS(p,x,'text')});main.appendChild(p)}
});
if(navAt&&det.children.length>2)navAt.parentNode.insertBefore(nav,navAt.nextSibling);
var total=Q.reduce(function(a,q){return a+q.words},0),done=[],acc=0;Q.forEach(function(q){done.push(acc);acc+=q.words});
var $=function(id){return document.getElementById(id)},rate=$('rate'),figs=$('figs'),notes=$('notes');
$('noteslab').querySelector('span').textContent=D.note+'s';if(!hasNotes)$('noteslab').style.display='none';
rate.value=load('rate','1.1');figs.checked=load('figs','1')==='1';notes.checked=load('notes','1')==='1';
function skip(q){return (q.kind==='fig'&&!figs.checked)||(q.kind==='note'&&!notes.checked)}
function show(){$('ratev').textContent=(+rate.value).toFixed(2).replace(/0$/,'')+'×';
  var left=cur<0?total:total-done[cur],min=Math.max(1,Math.round(left/(165*rate.value)));
  if(cur>=0){var sec='';for(var i=secs.length-1;i>=0;i--)if(secs[i]<=cur){sec=Q[secs[i]].el.textContent.trim();break}
    $('now').textContent=(sec?sec+' · ':'')+'about '+min+' min left';
    document.querySelector('#prog i').style.width=(100*done[cur]/total)+'%'}
  $('play').textContent=playing?'Pause':'Play'}
function mark(i){if(cur>=0)Q[cur].el.classList.remove('on');cur=i;if(i>=0&&i<Q.length){Q[i].el.classList.add('on');
  var r=Q[i].el.getBoundingClientRect();if(r.top<60||r.bottom>window.innerHeight-200)Q[i].el.scrollIntoView({block:'center',behavior:'smooth'});save('pos',i)}show()}
function pick(){var v=$('voice').value;for(var i=0;i<voices.length;i++)if(voices[i].name===v)return voices[i];return null}
function speak(i,dir){dir=dir||1;while(i>=0&&i<Q.length&&skip(Q[i]))i+=dir;
  if(i<0)i=0;if(i>=Q.length){stop();$('now').textContent='Finished.';return}
  mark(i);var my=++token;synth.cancel();var u=new SpeechSynthesisUtterance(Q[i].say);u.rate=+rate.value;var v=pick();if(v){u.voice=v;u.lang=v.lang}else u.lang='en-US';
  u.onend=function(){if(my===token&&playing)speak(i+1)};
  u.onerror=function(e){if(my===token&&playing&&e.error!=='interrupted'&&e.error!=='canceled')speak(i+1)};
  playing=true;show();synth.speak(u)}
function stop(){playing=false;token++;if(synth)synth.cancel();show();release()}
var lock=null;function hold(){try{if(navigator.wakeLock)navigator.wakeLock.request('screen').then(function(l){lock=l}).catch(function(){})}catch(e){}}
function release(){try{if(lock){lock.release();lock=null}}catch(e){}}
if(!synth){var w=el('div',null,'This browser cannot read aloud. The text below is still the cleaned-up version of the paper.');w.id='warn';main.insertBefore(w,main.firstChild);$('play').disabled=true}
else{
  var fill=function(){voices=synth.getVoices().filter(function(v){return /^en/i.test(v.lang)});if(!voices.length)voices=synth.getVoices();
    var s=$('voice'),want=load('voice','');s.innerHTML='';voices.forEach(function(v){var o=el('option',null,v.name+' ('+v.lang+')');o.value=v.name;if(v.name===want)o.selected=true;s.appendChild(o)})};
  fill();if(synth.onvoiceschanged!==undefined)synth.onvoiceschanged=fill;
  $('play').onclick=function(){if(playing)stop();else{hold();speak(cur<0?0:cur)}};
  $('back').onclick=function(){speak(Math.max(0,cur-1),-1)};
  $('fwd').onclick=function(){speak(cur+1)};
  $('nextsec').onclick=function(){for(var i=0;i<secs.length;i++)if(secs[i]>cur){speak(secs[i]);return}};
  main.addEventListener('click',function(e){var t=e.target.closest?e.target.closest('.s'):null;if(t){hold();speak(+t.dataset.i)}});
  det.addEventListener('click',function(e){if(e.target.tagName==='A'){e.preventDefault();det.open=false;hold();speak(+e.target.dataset.i)}});
  rate.oninput=function(){save('rate',rate.value);show();if(playing)speak(cur)};
  $('voice').onchange=function(){save('voice',$('voice').value);if(playing)speak(cur)};
  figs.onchange=function(){save('figs',figs.checked?'1':'0')};notes.onchange=function(){save('notes',notes.checked?'1':'0')};
  document.addEventListener('keydown',function(e){if(/INPUT|SELECT/.test(e.target.tagName))return;
    if(e.key===' '){e.preventDefault();$('play').click()}else if(e.key==='ArrowRight')$('fwd').click();else if(e.key==='ArrowLeft')$('back').click()});
  window.addEventListener('pagehide',function(){if(synth)synth.cancel()});
  var pos=+load('pos','-1');if(pos>0&&pos<Q.length){mark(pos);$('now').textContent='Picking up where you left off. Tap Play.'}
}
$('opt').onclick=function(){var m=$('more'),o=m.classList.toggle('open');this.setAttribute('aria-expanded',o)};
show();
})();
</script>
</body>
</html>
"""
