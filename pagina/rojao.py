"""Arte sazonal dos rojões (story e feed). Uso: python pagina/rojao.py  -> salva em work/"""
import pathlib, sys
RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import render
from render import CSS_BASE, A, b64, papel_alto, _render

OR, TQ, BR = "#F27A15", "#26D9D0", "#311C0A"

def burst(cx, cy, r, cor, n=10, rot=0):
    import math
    s = ""
    for i in range(n):
        a = math.radians(rot + i * 360 / n)
        x1, y1 = cx + math.cos(a) * r * .45, cy + math.sin(a) * r * .45
        x2, y2 = cx + math.cos(a) * r, cy + math.sin(a) * r
        s += f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="{cor}" stroke-width="9" stroke-linecap="round"/>'
        x3, y3 = cx + math.cos(a + .18) * r * 1.22, cy + math.sin(a + .18) * r * 1.22
        s += f'<circle cx="{x3:.0f}" cy="{y3:.0f}" r="6" fill="{cor}"/>'
    return s

def dog(w):
    return f'''<svg viewBox="0 0 520 262" width="{w}" xmlns="http://www.w3.org/2000/svg">
{burst(88, 84, 58, OR, 10, 8)}
{burst(436, 76, 50, TQ, 9, 20)}
{burst(440, 214, 28, OR, 8, 0)}
<g transform="translate(110,10)">
 <ellipse cx="62" cy="128" rx="34" ry="68" fill="#B8661C" transform="rotate(14 62 128)"/>
 <ellipse cx="238" cy="128" rx="34" ry="68" fill="#B8661C" transform="rotate(-14 238 128)"/>
 <ellipse cx="150" cy="140" rx="92" ry="86" fill="#EFB36A"/>
 <ellipse cx="150" cy="190" rx="54" ry="40" fill="#FFF3DC"/>
 <ellipse cx="150" cy="168" rx="20" ry="13" fill="{BR}"/>
 <path d="M150 181 v12" stroke="{BR}" stroke-width="6" stroke-linecap="round"/>
 <path d="M120 214 q15 -14 30 -4 q15 -10 30 4" stroke="{BR}" stroke-width="6" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
 <circle cx="110" cy="122" r="24" fill="#fff" stroke="{BR}" stroke-width="5"/>
 <circle cx="190" cy="122" r="24" fill="#fff" stroke="{BR}" stroke-width="5"/>
 <circle cx="113" cy="126" r="8" fill="{BR}"/><circle cx="187" cy="126" r="8" fill="{BR}"/>
 <path d="M84 92 L128 78" stroke="{BR}" stroke-width="7" stroke-linecap="round"/>
 <path d="M172 78 L216 92" stroke="{BR}" stroke-width="7" stroke-linecap="round"/>
 <path d="M236 38 q13 20 0 32 q-13 -12 0 -32z" fill="{TQ}"/>
 <path d="M66 42 q-12 18 0 30 q12 -12 0 -30z" fill="{TQ}"/>
 <path d="M4 150 q-12 10 0 20 M-10 142 q-18 18 0 36" stroke="{OR}" stroke-width="6" fill="none" stroke-linecap="round" transform="translate(-4,0)"/>
 <path d="M296 150 q12 10 0 20 M310 142 q18 18 0 36" stroke="{OR}" stroke-width="6" fill="none" stroke-linecap="round"/>
</g></svg>'''

ICON_CASA = f'<svg viewBox="0 0 48 48" width="62" height="62"><path d="M24 5 3 24h6v19h12V30h6v13h12V24h6z" fill="{OR}"/></svg>'
ICON_TAG = f'<svg viewBox="0 0 48 48" width="62" height="62"><path d="M24 3a8 8 0 0 0-3 15.4V24L9 36v9h30v-9L27 24v-5.6A8 8 0 0 0 24 3zm0 5a3 3 0 1 1 0 6 3 3 0 0 1 0-6z" fill="{OR}"/></svg>'
ICON_FOTO = f'<svg viewBox="0 0 48 48" width="62" height="62"><path d="M16 8l-3 5H7a4 4 0 0 0-4 4v21a4 4 0 0 0 4 4h34a4 4 0 0 0 4-4V17a4 4 0 0 0-4-4h-6l-3-5zm8 9a9.5 9.5 0 1 1 0 19 9.5 9.5 0 0 1 0-19zm0 5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9z" fill="{OR}"/></svg>'

TIPS = [
    (ICON_CASA, "Pet em cômodo calmo e fechado"),
    (ICON_TAG, "Coleira com plaquinha e telefone"),
    (ICON_FOTO, "Foto recente do pet no celular"),
]

def html(story, quando="NATAL E VIRADA DO ANO"):
    H, ch, top = (1920, 1500, 210) if story else (1350, 1293, 28)
    papel = papel_alto(ch) if story else b64(A / "poster.png")
    circ = render.CIRC_STORY if story else render.CIRC_FEED
    v = lambda a, b: a if story else b        # valor do story, valor do feed
    tips = "".join(f'<div class="tip">{ic}<span>{tx}</span></div>' for ic, tx in TIPS)
    return f"""<html><head><style>{CSS_BASE}
body{{width:1080px;height:{H}px;background:var(--cr) url({b64(A/'parede.jpg')}) center/cover}}
.card{{position:absolute;left:29px;top:{top}px;width:1022px;height:{ch}px;background:url({papel}) 0 0/100% 100% no-repeat;
  padding:{v(112,96)}px 128px {v(100,84)}px;display:flex;flex-direction:column;align-items:center}}
.card::before{{inset:72px 100px 81px 97px !important}}
.tag{{background:var(--or);color:#fff;font-family:Lilita;font-size:{v(50,48)}px;letter-spacing:1px;padding:10px 40px 6px;border-radius:18px;white-space:nowrap}}
h1{{font-family:Lilita;font-weight:400;text-align:center;line-height:1;margin-top:{v(22,14)}px;font-size:{v(148,132)}px;color:var(--br)}}
h2{{font-family:Lilita;font-weight:400;text-align:center;line-height:1;font-size:{v(78,72)}px;color:{OR};width:766px;margin-top:4px}}
.ill{{margin-top:{v(22,14)}px}}
.dicas{{background:var(--tq);color:var(--br);font-family:Lilita;font-size:44px;letter-spacing:1px;padding:8px 40px 4px;border-radius:16px;margin-top:{v(26,18)}px;white-space:nowrap;width:766px;text-align:center}}
.tips{{width:fit-content;margin-top:{v(30,16)}px;display:flex;flex-direction:column;gap:{v(26,16)}px}}
.tip{{display:flex;align-items:center;gap:22px;font-size:42px;font-weight:700;line-height:1.1;white-space:nowrap}}
.tip svg{{flex:none;width:64px;height:64px}}
.cta{{margin-top:auto;width:766px;background:var(--br);color:var(--cr);border-radius:20px;padding:16px 24px;text-align:center;font-size:33px;line-height:1.25}}
.cta b{{color:{OR};font-weight:900}}
.share{{width:766px;white-space:nowrap;margin-top:{v(22,16)}px;text-align:center;font-size:34px;font-weight:700;line-height:1.2}}
.share b{{color:{OR};font-weight:900}}
.lg{{height:{v(70,58)}px;margin-top:{v(18,12)}px}}
</style></head><body>
{circ}
<div class="card">
  <div class="tag">{quando}</div>
  <h1>ROJÃO</h1>
  <h2 class="fit">ASSUSTA OS PETS</h2>
  <div class="ill">{dog(v(520,350))}</div>
  <div class="dicas">DICAS PARA EVITAR FUGAS</div>
  <div class="tips">{tips}</div>
  <div class="cta">Pet sumiu? Preencha o formulário<br>pelo <b>link na bio</b> e a gente divulga no perfil</div>
  <div class="share"><b>Divulgue o perfil:</b> compartilhe com quem tem pet</div>
  <img class="lg" src="{b64(A/'logo.png')}">
</div>
</body></html>"""

if __name__ == "__main__":
    out = RAIZ / "work"
    out.mkdir(exist_ok=True)
    for nome, q in (("", "NATAL E VIRADA DO ANO"), ("virada_", "VIRADA DO ANO")):
        _render(html(True, q), 1080, 1920, f"{out}/{nome}story.png")
        _render(html(False, q), 1080, 1350, f"{out}/{nome}feed.png")
    from PIL import Image
    for nome in ("", "virada_"):
        for t in ("story", "feed"):
            Image.open(f"{out}/{nome}{t}.png").convert("RGB").save(f"{out}/rojao_{nome}{t}.jpg", "JPEG", quality=93)
    print("ok")
