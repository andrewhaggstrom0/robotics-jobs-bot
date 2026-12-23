"""Static link-in-bio page plus a private-ish preview page for approving a post."""
import html
import json
import shutil

from .render import FONTS

CSS = """
@font-face{font-family:BC;font-weight:500;src:url(fonts/BarlowCondensed-Medium.ttf)}
@font-face{font-family:BC;font-weight:600;src:url(fonts/BarlowCondensed-SemiBold.ttf)}
@font-face{font-family:BC;font-weight:700;src:url(fonts/BarlowCondensed-Bold.ttf)}
*{box-sizing:border-box}
body{margin:0;background:#fff;color:#161512;font:500 1.25rem/1.35 BC,"Arial Narrow",sans-serif}
header{background:#ffcd00;padding:2rem 1rem 1.25rem}
.in{max-width:46rem;margin:auto}
h1{font-size:clamp(2.6rem,11vw,4.5rem);line-height:.92;margin:0 0 .6rem;text-wrap:balance}
header p{margin:0 0 1.1rem;max-width:36rem}
input,select{font:inherit;color:inherit;background:#fff;border:2px solid #161512;border-radius:8px;
 padding:.5rem .7rem;min-height:48px}
form{display:flex;flex-wrap:wrap;gap:.6rem}
input{flex:1 1 100%}select{flex:1 1 8rem}
:focus-visible{outline:3px solid #1848d6;outline-offset:2px}
main{padding:0 1rem 4rem}main.in{box-sizing:content-box;max-width:min(46rem,calc(100% - 2rem))}
#count{margin:1rem 0 .25rem;color:#625e54}
ul{list-style:none;margin:0;padding:0}
li{border-top:2px solid #dedace}
li a{display:block;padding:.9rem 0;color:inherit;text-decoration:none}
li a:hover .t,li a:focus .t{text-decoration:underline;text-decoration-thickness:3px}
.c{display:flex;justify-content:space-between;gap:1rem;color:#625e54;font-weight:600}
.c span:last-child{flex:none}
.t{font-weight:700;font-size:1.6rem;line-height:1.12;margin:.1rem 0 .2rem;overflow-wrap:anywhere}
footer{border-top:2px solid #161512;padding-top:1rem;margin-top:1rem;color:#625e54;font-size:1.1rem}
footer a{color:inherit}
"""

JS = """
const D=JSON.parse(document.getElementById('d').textContent),$=i=>document.getElementById(i);
const day=864e5,ago=t=>{const d=x=>new Date(x).setHours(0,0,0,0),n=Math.round((d(Date.now())-d(t*1000))/day);
 return n<1?'Today':n===1?'1 day ago':n+' days ago'};
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;e.textContent=x;return e};
function draw(){
 const q=$('q').value.toLowerCase().split(/\\s+/).filter(Boolean),l=$('l').value,k=$('k').value;
 const r=D.filter(j=>(!l||j.l===l)&&(!k||j.d===k)&&
  q.every(w=>(j.c+' '+j.t+' '+j.w).toLowerCase().includes(w)));
 $('count').textContent=r.length+(r.length===1?' open role':' open roles');
 $('list').replaceChildren(...r.map(j=>{const li=document.createElement('li'),
  a=document.createElement('a'),c=el('div','c','');a.href=j.u;a.target='_blank';a.rel='noopener';
  c.append(el('span','',j.c),el('span','',ago(j.p)));
  a.append(c,el('div','t',j.t),el('div','',[j.l==='intern'?'Internship':'New grad',j.w,j.y]
   .filter(Boolean).join('  |  ')));li.append(a);return li}));
 if(!r.length)$('list').append(el('li','','No roles match. Clear a filter to see more.'));
}
['q','l','k'].forEach(i=>$(i).addEventListener('input',draw));
document.querySelector('form').addEventListener('submit',e=>e.preventDefault());draw();
"""


def write_index(jobs, cfg, now, out):
    rows = [{"c": j["company"], "t": j["title"], "w": " / ".join(j["locations"][:3]), "u": j["url"],
             "l": j["level"], "d": j["discipline"], "p": j["posted"], "y": j["pay"]}
            for j in sorted(jobs, key=lambda j: -j["posted"]) if j["url"].startswith("https://")]
    data = json.dumps(rows, separators=(",", ":")).replace("<", "\\u003c")
    brand = html.escape(cfg["brand"])
    (out / "index.html").write_text(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{brand}</title>
<meta name="description" content="Open robotics internships and new grad roles, updated daily.">
<style>{CSS}</style></head><body>
<header><div class="in"><h1>{brand}</h1>
<p>Open hardware and software robotics roles for interns and new grads. Updated {html.escape(now["label"])}.
Tap a role to apply on the company's site.</p>
<form role="search"><input id="q" type="search" placeholder="Company, title or city" aria-label="Search roles">
<select id="l" aria-label="Level"><option value="">All levels<option value="intern">Internships<option value="new_grad">New grad</select>
<select id="k" aria-label="Discipline"><option value="">All disciplines<option value="hardware">Hardware<option value="software">Software<option value="research">Research<option value="robotics">General robotics</select>
</form></div></header>
<main class="in"><p id="count" aria-live="polite"></p><ul id="list"></ul>
<footer>Sources: company job boards and the open lists kept by
<a href="https://github.com/SimplifyJobs">SimplifyJobs</a>. Always confirm details on the company's posting.</footer></main>
<script type="application/json" id="d">{data}</script><script>{JS}</script></body></html>""",
                                    encoding="utf-8")
    shutil.copytree(FONTS, out / "fonts", dirs_exist_ok=True)


def write_preview(manifest, out):
    m = manifest
    video = f'<video src="{m["dir"]}/reel.mp4" controls playsinline width="320"></video>' if m["reel"] else ""
    imgs = "".join(f'<img src="{m["dir"]}/{s["file"]}" width="300" alt="{html.escape(s["alt"], True)}">'
                   for s in m["slides"])
    (out / "preview.html").write_text(
        '<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"><title>Preview</title>'
        '<style>body{font:16px system-ui;margin:16px}img,video{margin:4px;max-width:100%}'
        f'pre{{white-space:pre-wrap}}</style><h1>{m["date"]}</h1>{video}<div>{imgs}</div>'
        f'<h2>Reel caption</h2><pre>{html.escape(m["reel_caption"])}</pre>'
        f'<h2>Carousel caption</h2><pre>{html.escape(m["carousel_caption"])}</pre>', encoding="utf-8")
