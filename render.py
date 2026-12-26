"""Gerador de artes do Cadê Meu Pet.
Uso: python3 render.py  (gera exemplos em out/)
Na automação: render_feed(dados, foto, saida) e render_story_encontrado(dados, foto, saida)."""
import base64, pathlib, html, os
from playwright.sync_api import sync_playwright

BASE = pathlib.Path(__file__).parent
A = BASE / "assets"

def b64(p):
    p = pathlib.Path(p)
    mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()

def font(name, file, weight):
    return f"@font-face{{font-family:'{name}';src:url({b64(A/file).replace('image/png','font/woff2')});font-weight:{weight};}}"

CSS_BASE = (
    font("Lilita", "paytone-one-latin-400-normal.woff2", 400)
    + font("Lato", "lato-latin-400-normal.woff2", 400)
    + font("Lato", "lato-latin-700-normal.woff2", 700)
    + font("Lato", "lato-latin-900-normal.woff2", 900)
    + """
:root{--tq:#26D9D0;--br:#311C0A;--or:#F27A15;--cr:#FFFEF5}
*{margin:0;padding:0;box-sizing:border-box}
body{background:var(--cr);font-family:Lato;color:var(--br);overflow:hidden;position:relative}
.c{position:absolute;border-radius:50%;background:var(--tq)}
.tape{position:absolute;width:150px;height:46px;background:rgba(226,214,186,.75);box-shadow:0 1px 2px rgba(0,0,0,.08)}
.fit{white-space:nowrap}

.card::before,.pol::before{content:'';position:absolute;inset:0;pointer-events:none;opacity:.55;mix-blend-mode:multiply;
 background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='600' height='600'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='3' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 .55  0 0 0 0 .5  0 0 0 0 .42  0 0 0 .35 0'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>"),
 url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='900' height='900'><filter id='m'><feTurbulence type='fractalNoise' baseFrequency='.012' numOctaves='2'/><feColorMatrix values='0 0 0 0 .6  0 0 0 0 .55  0 0 0 0 .45  0 0 0 .18 0'/></filter><rect width='100%' height='100%' filter='url(%23m)'/></svg>");}
.card>*,.pol>*{position:relative}
.pol>.tape{position:absolute}
body::after{content:'';position:absolute;inset:0;pointer-events:none;opacity:.35;mix-blend-mode:multiply;
 background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='500' height='500'><filter id='g'><feTurbulence type='fractalNoise' baseFrequency='.75' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 .5  0 0 0 0 .45  0 0 0 0 .4  0 0 0 .25 0'/></filter><rect width='100%' height='100%' filter='url(%23g)'/></svg>")}
"""
)

PIN = '<svg viewBox="0 0 24 24" width="40" height="40"><path fill="#F27A15" d="M12 2a7 7 0 0 0-7 7c0 5.2 7 13 7 13s7-7.8 7-13a7 7 0 0 0-7-7zm0 9.5A2.5 2.5 0 1 1 12 6.5a2.5 2.5 0 0 1 0 5z"/></svg>'
CAL = '<svg viewBox="0 0 24 24" width="38" height="38"><path fill="#F27A15" d="M7 2v2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-2V2h-2v2H9V2H7zm-2 7h14v11H5V9z"/></svg>'
HEART = '<svg viewBox="0 0 24 24" width="64" height="64"><path fill="#F27A15" d="M12 21s-7.5-4.6-9.7-9.3C.8 8.4 2.8 4.5 6.6 4.5c2.2 0 3.6 1.2 5.4 3.2 1.8-2 3.2-3.2 5.4-3.2 3.8 0 5.8 3.9 4.3 7.2C19.5 16.4 12 21 12 21z"/></svg>'

FIT_JS = """
document.querySelectorAll('.fit').forEach(el=>{
  const max=el.parentElement.clientWidth; let s=parseFloat(getComputedStyle(el).fontSize);
  while(el.scrollWidth>max && s>20){s-=2; el.style.fontSize=s+'px';}
});
"""

def papel_alto(h_css):
    """Papel (poster.png) esticado só no miolo, mantendo as fitas dos cantos. Altura do cartão em px (largura 1022)."""
    import io
    from PIL import Image
    im = Image.open(A / "poster.png").convert("RGBA")
    alvo = round(h_css * im.width / 1022)
    topo, base = im.crop((0, 0, im.width, 380)), im.crop((0, im.height - 380, im.width, im.height))
    meio = im.crop((0, 380, im.width, im.height - 380)).resize((im.width, alvo - 760), Image.LANCZOS)
    out = Image.new("RGBA", (im.width, alvo))
    out.paste(topo, (0, 0)); out.paste(meio, (0, 380)); out.paste(base, (0, alvo - 380))
    buf = io.BytesIO(); out.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

def e(t):
    return html.escape(t or "")

CIRC_FEED = """<div class="c" style="width:560px;height:560px;left:-300px;top:-250px"></div>
<div class="c" style="width:420px;height:420px;right:-230px;top:330px"></div>
<div class="c" style="width:520px;height:520px;left:-280px;bottom:-200px"></div>
<div class="c" style="width:600px;height:600px;right:-260px;bottom:-330px"></div>"""
CIRC_STORY = """<div class="c" style="width:560px;height:560px;left:-300px;top:-150px"></div>
<div class="c" style="width:420px;height:420px;right:-230px;top:520px"></div>
<div class="c" style="width:500px;height:500px;left:-290px;top:1020px"></div>
<div class="c" style="width:520px;height:520px;right:-250px;top:1480px"></div>
<div class="c" style="width:460px;height:460px;left:-200px;bottom:-230px"></div>"""

PY_PADRAO = 0.25  # altura do corte quando ninguém ajustou a foto (a página usa o mesmo valor)

def feed_html(d, foto, story=False):
    desap = d["tipo"] == "desaparecido"
    fem = bool(d.get("femea"))
    tag = ("DESAPARECIDA" if fem else "DESAPARECIDO") if desap else ("ENCONTRADA SEM TUTOR" if fem else "ENCONTRADO SEM TUTOR")
    tag_css = "background:var(--or);color:#fff" if desap else "background:var(--tq);color:var(--br)"
    ac = "#F27A15" if desap else "#26D9D0"
    ic = "#F27A15" if desap else "#12AFA6"
    pin, cal = PIN.replace("#F27A15", ic), CAL.replace("#F27A15", ic)
    titulo = d["nome"] if desap else d["especie"]
    cta = "Viu esse pet? Fale com" if desap else "É seu ou sabe de quem é? Fale com"
    H, ch, top, tn, lg = (1920, 1500, 210, 104, 84) if story else (1350, 1293, 28, 92, 72)
    papel = papel_alto(ch) if story else b64(A / "poster.png")
    circulos = CIRC_STORY if story else CIRC_FEED
    return f"""<html><head><style>{CSS_BASE}
body{{width:1080px;height:{H}px}}
body{{background:var(--cr) url({b64(A/'parede.jpg')}) center/cover}}
.card{{position:absolute;left:29px;top:{top}px;width:1022px;height:{ch}px;background:url({papel}) 0 0/100% 100% no-repeat;
  padding:90px 128px 109px;display:flex;flex-direction:column;align-items:center}}
.card::before{{inset:72px 100px 81px 97px !important}}
.tag{{{tag_css};font-family:Lilita;font-size:{64 if desap else 45}px;letter-spacing:1px;padding:10px 40px 6px;border-radius:18px;white-space:nowrap;z-index:2;margin-bottom:-52px;box-shadow:0 6px 16px rgba(49,28,10,.28)}}
.foto{{flex:1 1 0;min-height:0;width:766px;border-radius:26px;overflow:hidden;background:var(--br);outline:10px solid {ac};outline-offset:-1px}}
.foto{{position:relative}}
.foto img{{width:100%;height:100%;object-fit:cover;object-position:center {PY_PADRAO*100:.0f}%}}
.nomebox{{width:766px;text-align:center;margin-top:30px}}
.nome{{font-family:Lilita;font-size:{tn}px;line-height:1;display:inline-block;text-transform:uppercase}}
.info{{display:flex;gap:40px;margin-top:6px;margin-bottom:22px;font-size:38px;font-weight:700}}
.info span{{display:flex;align-items:center;gap:10px}}
.info span>*:first-child{{flex:none}}
.cta{{width:766px;background:var(--br);color:var(--cr);border-radius:20px;padding:12px 28px 10px;text-align:center}}
.cta small{{display:block;font-size:29px;font-weight:400;line-height:34px}}
.cta b{{font-family:Lilita;font-weight:400;font-size:52px;line-height:62px;display:inline-block;color:{ac}}}
.c{{background:{ac} !important}}
.lg{{height:{lg}px;margin-top:14px}}
</style></head><body>
{circulos}
<div class="card">
  <div class="tag">{tag}</div>
  <div class="foto"><img src="{b64(foto)}"></div>
  <div class="nomebox"><span class="nome fit">{e(titulo)}</span></div>
  <div class="info"><span>{pin}{e(d['bairro'])}</span><span>{cal}{e(d['data'])}</span></div>
  <div class="cta"><small>{cta}</small><div class="ctab"><b class="fit">@{e(d['contato'])}</b></div></div>
  <img class="lg" src="{b64(A/'logo.png')}">
</div>
</body></html>"""

def story_html(d, foto):
    return f"""<html><head><style>{CSS_BASE}
body{{background:var(--cr) url({b64(A/'parede.jpg')}) center/cover;width:1080px;height:1920px;display:flex;flex-direction:column;align-items:center}}
h1{{font-family:Lilita;font-weight:400;font-size:132px;line-height:.95;text-align:center;margin-top:210px}}
.pol{{position:relative;margin-top:60px;background:#fff;padding:28px 28px 104px;box-shadow:0 18px 40px rgba(49,28,10,.2);transform:rotate(-3deg)}}
.pol img{{width:600px;height:600px;object-fit:cover;display:block}}
.pol .n{{position:absolute;left:0;right:0;bottom:20px;text-align:center;font-family:Lilita;font-size:70px}}
.pol .n span{{display:inline-block;max-width:600px}}
.txt{{margin-top:64px;font-size:44px;text-align:center;line-height:1.25;width:820px}}
.txt b{{font-weight:900}}
.heart{{margin-top:24px}}
.logo{{margin-top:44px;height:160px}}
</style></head><body>
<div class="c" style="width:620px;height:620px;left:-260px;top:-330px"></div>
<div class="c" style="width:320px;height:320px;right:-190px;top:110px"></div>
<div class="c" style="width:300px;height:300px;left:-170px;top:1050px"></div>
<div class="c" style="width:520px;height:520px;right:-330px;bottom:-60px"></div>
<div class="c" style="width:700px;height:520px;left:-520px;bottom:-300px"></div>
<h1>VOLTOU<br>PRA CASA!</h1>
<div class="pol"><img src="{b64(foto)}"><div class="tape" style="left:50%;top:-22px;transform:translateX(-50%) rotate(-2deg)"></div>
<div class="n"><span class="fit">{e(d['nome'] or d['especie'])}</span></div></div>
<div class="txt">Caso solucionado!<br><b>Obrigado a todo mundo que compartilhou.</b></div>
<div class="heart">{HEART}</div>
<img class="logo" src="{b64(A/'logo.png')}">
</body></html>"""

AJUSTE_JS = """
([px,py,zoom])=>{const f=document.querySelector('.foto'),i=f.querySelector('img');
 const s=Math.max(f.clientWidth/i.naturalWidth,f.clientHeight/i.naturalHeight)*zoom,w=i.naturalWidth*s,h=i.naturalHeight*s;
 i.style.cssText=`position:absolute;max-width:none;width:${w}px;height:${h}px;left:${(f.clientWidth-w)*px}px;top:${(f.clientHeight-h)*py}px`;}
"""

def _render(markup, w, h, out, ajuste=None):
    with sync_playwright() as p:
        b = p.chromium.launch(channel=os.environ.get("PW_CHANNEL") or None)
        pg = b.new_page(viewport={"width": w, "height": h})
        pg.set_content(markup)
        pg.evaluate("document.fonts.ready.then(() => true)")
        pg.evaluate(FIT_JS)
        if ajuste:
            pg.evaluate(AJUSTE_JS, ajuste)
        pg.screenshot(path=str(out), type="png")
        b.close()

def render_feed(d, foto, out):
    _render(feed_html(d, foto), 1080, 1350, out, d.get("ajuste"))

def render_story_caso(d, foto, out):
    _render(feed_html(d, foto, story=True), 1080, 1920, out, d.get("ajuste"))

def render_story_encontrado(d, foto, out):
    _render(story_html(d, foto), 1080, 1920, out)

