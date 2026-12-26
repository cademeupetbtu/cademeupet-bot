"""Cadê Meu Pet — robô de publicação.

Roda a cada poucos minutos no GitHub Actions:
1. Lê os cliques de aprovação no Telegram.
2. Busca respostas novas do formulário no Tally.
3. Pede aprovação no Telegram (prévia da arte + legenda).
4. Publica no Instagram o que foi aprovado (carrossel ou story).
Estado fica em state.json (sem telefone, sem dados sensíveis).
"""
import difflib
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, urlencode

import requests
from PIL import ImageDraw, Image, ImageFilter, ImageEnhance, ImageOps

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:
    pass

import render

BASE = pathlib.Path(__file__).parent
STATE_FILE = BASE / "state.json"
MEDIA = BASE / "media"
WORK = BASE / "work"

TG = os.environ["TELEGRAM_TOKEN"]
TALLY = os.environ["TALLY_API_KEY"]
IG_TOKEN = os.environ["IG_TOKEN"]
FORM_ID = os.environ.get("TALLY_FORM_ID", "Kp1oLD")
PAGINA = "https://cademeupetbtu.github.io/cademeupet-bot/cartaz/"
FORM_ARTE = "zEeOBR"  # formulário auxiliar: enquadramento da foto escolhido pela pessoa
IG_USER = os.environ.get("IG_USER_ID", "17841460628568656")
LOCATION_ID = os.environ.get("IG_LOCATION_ID", "").strip()
REPO = os.environ.get("GITHUB_REPOSITORY", "cademeupetbtu/cademeupet-bot")
GRAPH = "https://graph.facebook.com/v25.0"

# ids das perguntas do formulário no Tally
Q = {
    "tipo": "oKydYP", "fotos": "GXzDaZ", "nome": "OdzYKR", "especie": "Vv0YXg",
    "onde": "Pv6YLV", "quando": "EvXDe4", "como": "rG6LRN", "insta": "4A8vYX",
    "whats": "j5yWra", "cartaz": "21evYj", "sexo": "bKRk6E", "destaque": "710BgL",
    "v_nome": "ZvNYAo", "v_insta": "NM6Yxl", "v_foto": "qodWqG",
}


# ---------------------------------------------------------------- utilidades
def log(*a):
    print(*a, flush=True)


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {}


def save_state(st):
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=1, sort_keys=True))


def git_commit_push(msg):
    paths = [p for p in ("state.json", "media") if (BASE / p).exists()]
    subprocess.run(["git", "add", "-A", *paths], check=True)
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode == 0:
        return None
    subprocess.run(["git", "commit", "-q", "-m", msg], check=True)
    for _ in range(3):
        if subprocess.run(["git", "push", "-q"]).returncode == 0:
            break
        subprocess.run(["git", "pull", "-q", "--rebase"], check=False)
    return subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip()


def norm_insta(s):
    """Só o nome do perfil, sem @ (nem repetido), espaços ou link. O @ é posto por quem usa."""
    s = (s or "").strip().lower().lstrip("@ ")
    s = re.sub(r"^(https?://)?(www\.|m\.)?instagram\.com/", "", s)
    s = s.split("?")[0].strip("/@ ")
    return s.split("/")[0].strip()


def fmt_data(s):
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").strftime("%d/%m")
    except Exception:
        return s or ""


# ---------------------------------------------------------------- telegram
def com_tentativas(fn, vezes=3):
    """Repete uma chamada de rede que falhou por instabilidade (só para o que pode repetir)."""
    for i in range(vezes):
        try:
            return fn()
        except (requests.RequestException, ValueError):
            if i == vezes - 1:
                raise
            time.sleep(2 * (i + 1))


def tg(method, files=None, **params):
    for k, v in list(params.items()):
        if isinstance(v, (dict, list)):
            params[k] = json.dumps(v, ensure_ascii=False)

    def chamar():
        for f in (files or {}).values():
            f.seek(0)
        r = requests.post(f"https://api.telegram.org/bot{TG}/{method}", data=params, files=files, timeout=60)
        return r.json()

    # no pior caso chega um aviso repetido; sem repetir, um pedido podia se perder
    j = com_tentativas(chamar)
    if not j.get("ok"):
        log("telegram erro", method, j)
    return j.get("result")


def tg_text(chat, text, buttons=None):
    p = {"chat_id": chat, "text": text, "disable_web_page_preview": True}
    if buttons:
        p["reply_markup"] = {"inline_keyboard": buttons}
    return tg("sendMessage", **p)


def tg_photos(chat, paths, caption=None):
    paths = [p for p in paths if p][:10]
    if len(paths) == 1:
        with open(paths[0], "rb") as f:
            return tg("sendPhoto", files={"photo": f}, chat_id=chat, caption=caption or "")
    files, media = {}, []
    for i, p in enumerate(paths):
        files[f"f{i}"] = open(p, "rb")
        media.append({"type": "photo", "media": f"attach://f{i}"})
    if caption:
        media[0]["caption"] = caption
    try:
        return tg("sendMediaGroup", files=files, chat_id=chat, media=media)
    finally:
        for f in files.values():
            f.close()


def tg_drop_buttons(chat, msg_id, note=None):
    if not msg_id:
        return tg_text(chat, note) if note else None
    tg("editMessageReplyMarkup", chat_id=chat, message_id=msg_id, reply_markup={"inline_keyboard": []})
    if note:
        tg("sendMessage", chat_id=chat, text=note, reply_to_message_id=msg_id, disable_web_page_preview=True)


# ---------------------------------------------------------------- tally
def tally_submissions(form=None):
    out, page = [], 1
    while True:
        def buscar():
            r = requests.get(
                f"https://api.tally.so/forms/{form or FORM_ID}/submissions",
                params={"filter": "completed", "page": page, "limit": 100},
                headers={"Authorization": f"Bearer {TALLY}"}, timeout=60)
            r.raise_for_status()
            return r.json()
        j = com_tentativas(buscar, vezes=4)
        out += j.get("submissions", [])
        if not j.get("hasMore"):
            return out
        page += 1


def ler_ajustes():
    """Enquadramentos enviados pela página: {pedido: {id, foto, corte:[px, py, zoom]}} (vale o mais recente)."""
    try:
        subs = tally_submissions(FORM_ARTE)
    except Exception as e:
        log("ajustes de arte indisponíveis:", e)
        return {}
    out = {}
    for s in sorted(subs, key=lambda x: x.get("submittedAt", "")):
        m = re.search(r'"([A-Za-z0-9]{4,20})_(\d|h[0-9a-f]{16})_(\d{1,4})_(\d{1,4})_(\d{4})"', json.dumps(s.get("responses", [])))
        if not m:
            continue
        px, py, zoom = (int(m.group(i)) / 1000 for i in (3, 4, 5))
        if px <= 1 and py <= 1 and 1 <= zoom <= 3:
            out[m.group(1)] = {"id": s["id"], "foto": m.group(2), "corte": [px, py, zoom]}
    return out


def eh_femea(sexo, como):
    """Fêmea se marcou 'Fêmea'; sem resposta (pedidos antigos), procura na descrição."""
    s = (sexo or "").lower()
    if "fêmea" in s or "femea" in s:
        return True
    if s and "sei" not in s:
        return False
    return bool(re.search(r"\b(fêmea|femea|gata|cadela)\b", (como or "").lower()))


def answers(sub):
    a = {}
    for resp in sub.get("responses", []):
        a[resp.get("questionId")] = resp.get("answer")
    def txt(key):
        v = a.get(Q[key])
        if isinstance(v, list):
            v = ", ".join(str(x) for x in v if not isinstance(x, dict))
        return (v or "").strip() if isinstance(v, str) else (str(v) if v else "")
    def files(key):
        v = a.get(Q[key]) or []
        return [f.get("url") for f in v if isinstance(f, dict) and f.get("url")]
    tipo_raw = txt("tipo").lower()
    tipo = "voltou" if "voltou" in tipo_raw else ("encontrado" if "encontrei" in tipo_raw else "desaparecido")
    return {
        "tipo": tipo, "fotos": files("fotos"), "nome": txt("nome"), "especie": txt("especie") or "Animal",
        "onde": txt("onde"), "quando": txt("quando"), "como": txt("como"), "insta": norm_insta(txt("insta")),
        "whats": txt("whats"), "cartaz": txt("cartaz"), "destaque": txt("destaque"), "femea": eh_femea(txt("sexo"), txt("como")),
        "v_nome": txt("v_nome"), "v_insta": norm_insta(txt("v_insta")), "v_foto": files("v_foto"),
    }


# ---------------------------------------------------------------- imagens
def baixar(url, dest):
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    im = Image.open(io.BytesIO(r.content))
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((2000, 2000))
    im.save(dest, "JPEG", quality=92)
    return dest


def foto_4x5(src, dest):
    """Foto inteira dentro de 1080x1350, com fundo desfocado da própria foto."""
    im = Image.open(src).convert("RGB")
    W, H = 1080, 1350
    bg = ImageOps.fit(im, (W, H)).filter(ImageFilter.GaussianBlur(40))
    bg = ImageEnhance.Brightness(bg).enhance(0.7)
    esc = min(W / im.width, H / im.height)
    fg = im.resize((max(1, round(im.width * esc)), max(1, round(im.height * esc))), Image.LANCZOS)
    bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
    bg.save(dest, "JPEG", quality=92)
    return dest


def png_to_jpg(src, dest):
    Image.open(src).convert("RGB").save(dest, "JPEG", quality=93)
    return dest


def story_do_post(arte_jpg, dest, tipo):
    """Arte do feed (1080x1350) centralizada num story 1080x1920, fundo na cor do tipo (laranja/turquesa)."""
    im = Image.open(arte_jpg).convert("RGB")
    W, H = 1080, 1920
    cor = (242, 122, 21) if tipo == "desaparecido" else (38, 217, 208)
    bg = Image.new("RGB", (W, H), cor)
    fg = im.resize((round(im.width * 0.92), round(im.height * 0.92)), Image.LANCZOS)
    x, y = (W - fg.width) // 2, (H - fg.height) // 2
    sombra = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sombra).rectangle([x, y + 14, x + fg.width, y + fg.height + 14], fill=90)
    bg.paste((60, 30, 10), mask=sombra.filter(ImageFilter.GaussianBlur(26)))
    bg.paste(fg, (x, y))
    bg.save(dest, "JPEG", quality=92)
    return dest


def preparar_fotos(sid, urls):
    d = WORK / sid
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for i, u in enumerate(urls[:5]):
        p = d / f"orig_{i}.jpg"
        if not p.exists():
            try:
                baixar(u, p)
            except Exception as e:
                log("falha ao baixar foto", sid, i, e)
                continue
        out.append(p)
    return out


def digital_foto(p):
    """Impressão digital de 64 bits da foto (a página calcula igual): claro/escuro entre vizinhos numa grade 9x8."""
    with Image.open(p) as im:
        g = list(im.convert("L").resize((9, 8), Image.BOX).getdata())
    return int("".join("1" if g[y * 9 + x] > g[y * 9 + x + 1] else "0" for y in range(8) for x in range(8)), 2)


def foto_do_ajuste(sid, ans, aj):
    """Qual foto do pedido a pessoa enquadrou: pelo número ou pela impressão digital. None se não veio no pedido."""
    f = aj["foto"]
    if not f.startswith("h"):
        return int(f) if int(f) < len(ans["fotos"]) else None
    alvo = int(f[1:], 16)
    difs = [(bin(digital_foto(p) ^ alvo).count("1"), i) for i, p in enumerate(preparar_fotos(sid, ans["fotos"]))]
    log("ajuste", sid, "diferença por foto:", difs)
    return min(difs)[1] if difs and min(difs)[0] <= 8 else None


def local_arte(onde, limite=50):
    """Local para a arte: partes inteiras separadas por virgula, sem cortar palavra, sempre terminando em Botucatu."""
    partes = [x.strip(" .-–") for x in re.split(r"[,;]| - | – ", onde or "") if x.strip(" .-–")]
    partes = [x for x in partes if not re.fullmatch(r"botucatu(\s*[-/]\s*sp)?", x, re.I)]
    peq = {"de", "da", "do", "das", "dos", "e", "a", "o", "em", "na", "no", "nas", "nos", "com", "perto"}

    def bonito(t):
        if t.isupper():
            t = t.lower()
        return " ".join(w if (i and w.lower() in peq) else w[:1].upper() + w[1:] for i, w in enumerate(t.split()))

    partes = [bonito(x) for x in partes]
    saida = []
    for x in partes:
        if len(", ".join(saida + [x])) <= limite:
            saida.append(x)
        else:
            break
    if not saida and partes:
        corte = partes[0][:limite].rsplit(" ", 1)[0] or partes[0][:limite]
        saida = [corte + "…"]
    return ", ".join(saida + ["Botucatu"])


def dados_arte(ans):
    return {
        "tipo": ans["tipo"], "nome": ans["nome"] or ans["especie"], "especie": ans["especie"],
        "bairro": local_arte(ans["onde"]), "data": fmt_data(ans["quando"]), "contato": ans["insta"] or "cademeupetbtu",
        "femea": ans.get("femea", False), "ajuste": ans.get("ajuste"),
    }


def arte_feed(sid, ans, fotos, capa):
    d = WORK / sid
    png = d / f"arte_{capa}.png"
    render.render_feed(dados_arte(ans), fotos[capa], png)
    return png_to_jpg(png, d / f"arte_{capa}.jpg")


def arte_story(sid, ans, fotos, capa):
    """Versão 9:16 da arte do caso (layout próprio, área segura respeitada)."""
    d = WORK / sid
    png = d / f"story_caso_{capa}.png"
    render.render_story_caso(dados_arte(ans), fotos[capa], png)
    return png_to_jpg(png, d / f"story_caso_{capa}.jpg")


# ---------------------------------------------------------------- legenda
def legenda(ans):
    cap = lambda t: t[:1].upper() + t[1:] if t else t
    if ans["tipo"] == "desaparecido":
        linhas = ["[DESAPARECIDA]" if ans.get("femea") else "[DESAPARECIDO]", f"Nome: {cap(ans['nome']) or 'não informado'}", f"Espécie: {ans['especie']}"]
    else:
        linhas = ["[ENCONTRADA SEM TUTOR]" if ans.get("femea") else "[ENCONTRADO SEM TUTOR]", f"Espécie: {ans['especie']}"]
    linhas += [f"📍 Onde: {ans['onde']}", f"📅 Quando: {fmt_data(ans['quando'])}"]
    if ans.get("destaque"):
        linhas += ["", f"⚠️ Importante: {ans['destaque'][:200]}"]
    if ans["como"]:
        linhas += ["", f"({ans['como'][:1500]})"]
    contato = f"@{ans['insta']}" if ans["insta"] else "o direct do @cademeupetbtu"
    linhas += ["", ("Viu esse pet? Fale com " if ans["tipo"] == "desaparecido" else "É seu ou sabe de quem é? Fale com ") + contato]
    linhas += ["", "Compartilhe pra ajudar! 🧡", "#Botucatu #PetPerdido #CadeMeuPet"]
    return "\n".join(linhas)[:2150]


# ---------------------------------------------------------------- instagram
def ig_post(path, **params):
    params["access_token"] = IG_TOKEN
    # preparar mídia pode repetir (rascunho sem uso não aparece); publicar, nunca: ver ig_publicar
    chamar = lambda: requests.post(f"{GRAPH}/{path}", data=params, timeout=120).json()
    j = chamar() if path.endswith("media_publish") else com_tentativas(chamar)
    if "error" in j:
        raise RuntimeError(f"Instagram: {j['error'].get('message')}")
    return j


def ig_get(path, **params):
    params["access_token"] = IG_TOKEN
    return com_tentativas(lambda: requests.get(f"{GRAPH}/{path}", params=params, timeout=60).json())


def ig_publicar(cid):
    """Publica sem risco de duplicar: se a conexão cair, pergunta ao Instagram se já saiu antes de tentar de novo."""
    for i in range(2):
        try:
            return ig_post(f"{IG_USER}/media_publish", creation_id=cid)["id"]
        except (requests.RequestException, ValueError) as e:
            log("conexão caiu ao publicar, conferindo:", e)
            time.sleep(15)
            situacao = ig_get(cid, fields="status_code").get("status_code")
            if situacao == "PUBLISHED":
                return None
            if situacao != "FINISHED" or i:
                raise RuntimeError(f"conexão caiu ao publicar (situação: {situacao}). Confira no perfil antes de tocar em Publicar de novo")


def ig_link(mid):
    """(id, link) do post; sem id (conexão caiu), usa o post mais recente do perfil. Nunca derruba a publicação."""
    try:
        if not mid:
            mid = ig_get(f"{IG_USER}/media", fields="id", limit=1)["data"][0]["id"]
        return mid, ig_get(mid, fields="permalink").get("permalink", "")
    except Exception as e:
        log("publicado, mas sem link:", e)
        return mid or "", ""


def ig_wait(cid, tentativas=30):
    for _ in range(tentativas):
        s = ig_get(cid, fields="status_code").get("status_code")
        if s == "FINISHED":
            return
        if s in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram recusou a midia ({s})")
        time.sleep(4)
    raise RuntimeError("Instagram demorou demais pra processar")


def url_publica(sha, rel):
    return f"https://cdn.jsdelivr.net/gh/{REPO}@{sha}/{rel}"


def publicar_carrossel(sha, rels, caption):
    filhos = []
    for rel in rels:
        c = ig_post(f"{IG_USER}/media", image_url=url_publica(sha, rel), is_carousel_item="true")["id"]
        filhos.append(c)
    for c in filhos:
        ig_wait(c)
    p = {"media_type": "CAROUSEL", "children": ",".join(filhos), "caption": caption}
    cid = None
    if LOCATION_ID:
        try:
            cid = ig_post(f"{IG_USER}/media", location_id=LOCATION_ID, **p)["id"]
        except Exception as e:
            log("localização recusada, publicando sem:", e)
    if not cid:
        cid = ig_post(f"{IG_USER}/media", **p)["id"]
    ig_wait(cid)
    return ig_link(ig_publicar(cid))


def publicar_story(sha, rel):
    cid = ig_post(f"{IG_USER}/media", image_url=url_publica(sha, rel), media_type="STORIES")["id"]
    ig_wait(cid)
    return ig_publicar(cid)


def publicar_reel(sha, rel, caption):
    """Reel so na aba Reels (share_to_feed=false); audio ja vai dentro do mp4."""
    cid = ig_post(f"{IG_USER}/media", video_url=url_publica(sha, rel), media_type="REELS",
                  caption=caption, share_to_feed="false")["id"]
    ig_wait(cid, 75)
    return ig_link(ig_publicar(cid))


def publicar_story_video(sha, rel):
    cid = ig_post(f"{IG_USER}/media", video_url=url_publica(sha, rel), media_type="STORIES")["id"]
    ig_wait(cid, 75)
    return ig_publicar(cid)


# ---------------------------------------------------------------- fluxos
def link_ajuste(sid, ans):
    """Página de ajuste da foto já com tudo preenchido (sem WhatsApp). As fotos vão na mesma ordem do pedido."""
    q = {"adm": "1", "sid": sid, "tipo": "sumiu" if ans["tipo"] == "desaparecido" else "encontrei", "nome": ans["nome"][:40],
         "especie": ans["especie"][:20], "sexo": "Fêmea" if ans.get("femea") else "Macho", "onde": ans["onde"][:80],
         "quando": ans["quando"], "insta": ans["insta"][:40]}
    url = PAGINA + "?" + urlencode(q) + "&foto="
    for i, f in enumerate(ans["fotos"][:5]):
        parte = ("," if i else "") + quote(f, safe="")
        if len(url) + len(parte) > 2000:
            break
        url += parte
    return url


def enviar_previa(st, chat, sid, ans):
    caso = st["casos"][sid]
    fotos = preparar_fotos(sid, ans["fotos"])
    if not fotos:
        tg_text(chat, f"⚠️ Pedido {sid}: não consegui baixar as fotos. Confira no Tally.")
        caso["status"] = "erro"
        return
    if caso.get("ajuste") and len(fotos) != len(ans["fotos"][:5]):
        caso.pop("ajuste")  # alguma foto não baixou: a numeração não bate mais
    capa = caso.get("capa", 0) % len(fotos)
    ans["ajuste"] = caso.get("ajuste")
    arte = arte_feed(sid, ans, fotos, capa)
    tg_photos(chat, [arte] + fotos[:9])
    fem = ans.get("femea")
    tipo = ("🔴 DESAPARECIDA" if fem else "🔴 DESAPARECIDO") if ans["tipo"] == "desaparecido" else ("🟢 ENCONTRADA SEM TUTOR" if fem else "🟢 ENCONTRADO SEM TUTOR")
    info = (f"{tipo}  •  pedido {sid}\n"
            + ("📐 Foto ajustada\n" if caso.get("ajuste") else "") +
            f"WhatsApp: {ans['whats'] or '—'} (cartaz: {ans['cartaz'] or '—'})\n"
            + (f"Confira se o perfil abre: https://www.instagram.com/{quote(ans['insta'])}/\n" if ans["insta"] else "") + "\n"
            f"LEGENDA:\n{legenda(ans)}")
    botoes = [[{"text": "✅ Publicar", "callback_data": f"a:{sid}"},
               {"text": "❌ Recusar", "callback_data": f"r:{sid}"}]]
    if len(fotos) > 1:
        botoes.append([{"text": f"🔄 Trocar capa ({capa + 1}/{len(fotos)})", "callback_data": f"c:{sid}"}])
    ajustar = [{"text": "📐 Ajustar a foto", "url": link_ajuste(sid, ans)}]
    m = tg_text(chat, info, botoes + [ajustar]) or tg_text(chat, info, botoes)  # se o Telegram recusar o link, vai sem ele
    caso["msg"] = m and m.get("message_id")
    caso["status"] = "aguardando"


def aprovar_post(st, chat, sid, ans):
    caso = st["casos"][sid]
    fotos = preparar_fotos(sid, ans["fotos"])
    capa = caso.get("capa", 0) % len(fotos)
    ans["ajuste"] = caso.get("ajuste")
    arte = arte_feed(sid, ans, fotos, capa)
    pasta = MEDIA / sid
    pasta.mkdir(parents=True, exist_ok=True)
    rels = []
    destino = pasta / "0_arte.jpg"
    destino.write_bytes(arte.read_bytes())
    rels.append(f"media/{sid}/0_arte.jpg")
    for i, f in enumerate(fotos):
        foto_4x5(f, pasta / f"{i + 1}_foto.jpg")
        rels.append(f"media/{sid}/{i + 1}_foto.jpg")
    (pasta / "capa.jpg").write_bytes(fotos[capa].read_bytes())
    try:
        try:
            (pasta / "story_novo.jpg").write_bytes(arte_story(sid, ans, fotos, capa).read_bytes())
        except Exception as e:
            log("layout de story falhou, usando fundo simples:", e)
            story_do_post(arte, pasta / "story_novo.jpg", ans["tipo"])
    except Exception as e:
        log("falha ao montar story do post", sid, e)
    sha = git_commit_push(f"midia do pedido {sid}")
    time.sleep(5)
    mid, link = publicar_carrossel(sha, rels, legenda(ans))
    caso.update(status="publicado", ig=mid, link=link, nome=ans["nome"], especie=ans["especie"],
                insta=ans["insta"], tipo=ans["tipo"], em=datetime.now(timezone.utc).isoformat()[:10])
    save_state(st)  # já saiu no feed: daqui pra frente nenhuma falha pode fazer publicar de novo
    aviso = f"✅ Publicado: {link}"
    if (pasta / "story_novo.jpg").exists():
        try:
            publicar_story(sha, f"media/{sid}/story_novo.jpg")
            aviso += "\n📲 Story automático publicado também."
        except Exception as e:
            log("falha no story do post", sid, e)
            aviso += f"\n⚠️ Story automático falhou: {e}"
    tg_drop_buttons(chat, caso.get("msg"))
    m = tg_text(chat, aviso + "\nQuando voltar pra casa, toque abaixo: sai um story com a foto que já temos.",
                [[{"text": "🎉 Voltou pra casa", "callback_data": f"v:{sid}"},
                  {"text": "⏹ Encerrar", "callback_data": f"e:{sid}"}]])
    caso["msg_repost"] = m and m.get("message_id")


def simples(s):
    """Texto em minúsculas, sem acento e sem espaço sobrando, pra comparar nomes."""
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return " ".join("".join(ch for ch in s if not unicodedata.combining(ch)).split())


def achar_caso(st, ans, situacoes=("publicado",)):
    """Liga o aviso de 'voltou' ao post. Primeiro pelo @; se o @ veio com erro de digitação, pelo nome do pet.
    Quem usa mostra um alerta quando o @ não bate, e nada sai sem aprovação."""
    alvo_i, alvo_n = ans["v_insta"], simples(ans["v_nome"])
    cands = [(k, c) for k, c in st["casos"].items() if c.get("status") in situacoes and c.get("tipo") == "desaparecido"]
    cands.sort(key=lambda kc: kc[1].get("em", ""), reverse=True)
    for k, c in cands:
        if alvo_i and c.get("insta") == alvo_i and (not alvo_n or alvo_n in simples(c.get("nome")) or not c.get("nome")):
            return k
    for k, c in cands:
        if alvo_i and c.get("insta") == alvo_i:
            return k

    def parecido(c):
        return difflib.SequenceMatcher(None, alvo_i, c.get("insta") or "").ratio() if alvo_i and c.get("insta") else 0

    mesmo_nome = [(k, c) for k, c in cands if alvo_n and simples(c.get("nome")) == alvo_n]
    quase = [(k, c) for k, c in mesmo_nome if parecido(c) >= 0.8]
    if quase:
        return max(quase, key=lambda kc: parecido(kc[1]))[0]
    # só o nome igual: vale apenas para caso em aberto e sem outro pet com o mesmo nome
    if len(mesmo_nome) == 1 and mesmo_nome[0][1].get("status") == "publicado":
        return mesmo_nome[0][0]
    return None


def montar_story(st, sid, ans, alvo):
    d = WORK / sid
    d.mkdir(parents=True, exist_ok=True)
    foto = None
    if ans["v_foto"]:
        try:
            foto = baixar(ans["v_foto"][0], d / "casa.jpg")
        except Exception as e:
            log("foto voltou falhou", e)
    if not foto:
        foto = MEDIA / alvo / "capa.jpg"
    c = st["casos"][alvo]
    png = d / "story.png"
    render.render_story_encontrado({"nome": ans["v_nome"] or c.get("nome"), "especie": c.get("especie", "")}, foto, png)
    return png_to_jpg(png, d / "story.jpg")


def enviar_previa_voltou(st, chat, sid, ans):
    caso = st["casos"][sid]
    alvo = achar_caso(st, ans)
    ja = None if alvo else achar_caso(st, ans, ("solucionado", "encerrado"))
    if ja and not ans["v_foto"]:
        tg_text(chat, f"💛 {nome_caso(st['casos'][ja])} (@{ans['v_insta']}): a pessoa avisou que voltou, mas o caso já estava resolvido e não veio foto. Nada a fazer.")
        caso["status"] = "ja_resolvido"
        return
    alvo = alvo or ja
    if not alvo:
        tg_text(chat, f"💛 Aviso de pet que voltou pra casa: {ans['v_nome'] or '?'} (@{ans['v_insta'] or '?'}).\n"
                      f"Não achei o post correspondente. Confira manualmente.")
        caso["status"] = "sem_post"
        return
    caso["alvo"] = alvo
    tg_photos(chat, [montar_story(st, sid, ans, alvo)])
    link = st["casos"][alvo].get("link", "")
    aviso = "\nO caso já estava resolvido, mas chegou uma foto nova." if ja else ""
    insta_post = st["casos"][alvo].get("insta") or ""
    if insta_post != ans["v_insta"]:
        aviso += (f"\n⚠️ Achei pelo nome do pet. O @ do aviso ({'@' + ans['v_insta'] if ans['v_insta'] else 'em branco'}) "
                  f"é diferente do @ do post ({'@' + insta_post if insta_post else 'em branco'}). Confira se é o mesmo.")
    m = tg_text(chat, f"💛 VOLTOU PRA CASA  •  pedido {sid}\nPost original: {link}{aviso}\nPublicar o story?",
                [[{"text": "✅ Publicar story", "callback_data": f"a:{sid}"},
                  {"text": "❌ Recusar", "callback_data": f"r:{sid}"}]])
    caso["msg"] = m and m.get("message_id")
    caso["status"] = "aguardando"


def aprovar_voltou(st, chat, sid, ans):
    caso = st["casos"][sid]
    jpg = montar_story(st, sid, ans, caso["alvo"])
    pasta = MEDIA / sid
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "story.jpg").write_bytes(jpg.read_bytes())
    sha = git_commit_push(f"story do pedido {sid}")
    time.sleep(5)
    publicar_story(sha, f"media/{sid}/story.jpg")
    alvo = st["casos"].get(caso["alvo"], {})
    alvo["status"] = "solucionado"
    caso["status"] = "publicado"
    tg_drop_buttons(chat, caso.get("msg"),
                    "✅ Story publicado!\nFalta só você: adicionar o story ao destaque Solucionados "
                    f"e arquivar o post original: {alvo.get('link', '')}")


# ---------------------------------------------------------------- reposts e resolução
FUSO = timezone(timedelta(hours=-3))  # Brasília (sem horário de verão)


def nome_caso(c):
    return (c.get("nome") or c.get("especie") or "pet").strip().title()


def processar_reposts(st, chat):
    """Repost semanal automático (story) dos casos em aberto, até 60 dias. Só entre 9h e 20h."""
    agora = datetime.now(FUSO)
    if not (9 <= agora.hour < 20):
        return
    hoje = agora.date()
    feitos, sha = 0, None
    for sid, c in st["casos"].items():
        if feitos >= 3:
            break
        if c.get("status") != "publicado" or not c.get("em"):
            continue
        rel = f"media/{sid}/story_novo.jpg"
        if not (BASE / rel).exists():
            continue
        desde = date.fromisoformat(c["em"])
        if (hoje - desde).days > 60:
            c["status"] = "encerrado"
            tg_text(chat, f"⏹ {nome_caso(c)}: 60 dias sem resolução, parei de repostar. Post: {c.get('link', '')}")
            continue
        ref = date.fromisoformat(c["repost_em"]) if c.get("repost_em") else desde
        if (hoje - ref).days < 7:
            continue
        try:
            sha = sha or subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip()
            publicar_story(sha, rel)
        except Exception as e:
            log("erro repost", sid, e)
            continue
        c["repost_em"] = hoje.isoformat()
        c["reposts"] = c.get("reposts", 0) + 1
        m = tg_text(chat, f"🔁 Repost automático: {nome_caso(c)} (repost {c['reposts']}).\nPost: {c.get('link', '')}\n"
                          "Se já voltou pra casa, toque abaixo.",
                    [[{"text": "🎉 Voltou pra casa", "callback_data": f"v:{sid}"},
                      {"text": "⏹ Encerrar", "callback_data": f"e:{sid}"}]])
        c["msg_repost"] = m and m.get("message_id")
        feitos += 1
        save_state(st)


def voltou_automatico(st, chat, sid):
    """Story 'Voltou pra casa!' com a foto original do caso, sem precisar do formulário."""
    c = st["casos"][sid]
    d = WORK / sid
    d.mkdir(parents=True, exist_ok=True)
    png = d / "story_voltou.png"
    render.render_story_encontrado({"nome": c.get("nome") or c.get("especie"), "especie": c.get("especie", "")},
                                   MEDIA / sid / "capa.jpg", png)
    jpg = png_to_jpg(png, d / "story_voltou.jpg")
    (MEDIA / sid / "story_voltou.jpg").write_bytes(jpg.read_bytes())
    sha = git_commit_push(f"story voltou do caso {sid}") or subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip()
    time.sleep(5)
    publicar_story(sha, f"media/{sid}/story_voltou.jpg")
    c["status"] = "solucionado"
    tg_photos(chat, [jpg])
    tg_drop_buttons(chat, c.get("msg_repost"),
                    "✅ Story 'Voltou pra casa!' publicado!\nFalta só você: adicionar o story ao destaque Solucionados "
                    f"e arquivar o post original: {c.get('link', '')}")


def acao_caso(st, chat, tipo, sid):
    c = st["casos"].get(sid)
    if not c or c.get("status") != "publicado":
        tg_text(chat, "Esse caso já foi tratado ou não está mais em aberto.")
        return
    if tipo == "e":
        c["status"] = "encerrado"
        tg_drop_buttons(chat, c.get("msg_repost"), f"⏹ {nome_caso(c)}: encerrado. Sem mais reposts.")
    else:
        voltou_automatico(st, chat, sid)


def comando(st, chat, txt):
    """/voltou <nome ou @insta>  |  /encerrar <nome ou @insta>  (sem nome: lista os casos em aberto)"""
    cmd, _, termo = txt.partition(" ")
    tipo = "v" if cmd.lower().startswith("/voltou") else "e"
    termo = termo.strip().lower().lstrip("@")
    abertos = [(k, c) for k, c in st["casos"].items()
               if c.get("status") == "publicado" and (MEDIA / k / "story_novo.jpg").exists()]
    if not termo:
        linhas = [f"• {nome_caso(c)}" + (f" (@{c['insta']})" if c.get("insta") else "") for _, c in abertos]
        tg_text(chat, ("Casos em aberto:\n" + "\n".join(linhas) + f"\n\nUse, por exemplo: {cmd} {abertos[0][1].get('nome') or 'nome'}")
                if abertos else "Nenhum caso em aberto no momento.")
        return
    achados = [(k, c) for k, c in abertos
               if termo in (c.get("nome") or "").lower() or termo in (c.get("especie") or "").lower()
               or termo == (c.get("insta") or "").lower()]
    if len(achados) == 1:
        acao_caso(st, chat, tipo, achados[0][0])
    elif not achados:
        tg_text(chat, f"Não achei caso em aberto com '{termo}'. Mande {cmd} sem nome pra ver a lista.")
    else:
        tg_text(chat, "Achei mais de um:\n" + "\n".join(f"• {nome_caso(c)}" + (f" (@{c['insta']})" if c.get("insta") else "")
                                                          for _, c in achados) + "\nSeja mais específico.")


# ---------------------------------------------------------------- agenda
def processar_agenda(st, chat):
    """Publica itens avulsos de agenda.json (fixado, dicas, alertas).
    Item: {"id", "tipo": "carrossel"|"story", "imgs": ["media/..."], "legenda", "quando" (opcional, ISO)}"""
    arq = BASE / "agenda.json"
    if not arq.exists():
        return
    feitos = st.setdefault("agenda", {})
    agora = datetime.now(timezone.utc)
    sha = None
    for item in json.loads(arq.read_text()):
        iid = item["id"]
        reg = feitos.get(iid, {})
        if reg.get("id") or reg.get("tentativas", 0) >= 3:
            continue
        quando = item.get("quando")
        if quando:
            dt = datetime.fromisoformat(quando)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt > agora:
                continue
        try:
            sha = sha or subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip()
            if item["tipo"] == "reel":
                mid, link = publicar_reel(sha, item["video"], item.get("legenda", ""))
            elif item["tipo"] == "story_video":
                mid, link = publicar_story_video(sha, item["video"]), ""
            elif item["tipo"] == "story":
                mid, link = publicar_story(sha, item["imgs"][0]), ""
            else:
                mid, link = publicar_carrossel(sha, item["imgs"], item.get("legenda", ""))
            feitos[iid] = {"id": mid, "link": link, "em": agora.isoformat()}
            tg_text(chat, f"✅ Publicado ({iid}) {link}")
        except Exception as e:
            log("erro agenda", iid, e)
            feitos[iid] = {"tentativas": reg.get("tentativas", 0) + 1, "erro": str(e)}
            tg_text(chat, f"⚠️ Erro na agenda ({iid}): {e}")
        save_state(st)


# ---------------------------------------------------------------- principal
def main():
    st = load_state()
    st.setdefault("casos", {})
    chat = os.environ.get("TELEGRAM_CHAT_ID") or st.get("chat")

    # 1) cliques e mensagens no Telegram
    wh = tg("getWebhookInfo") or {}
    if wh.get("url"):
        log("webhook ativo, removendo:", wh.get("url"))
        tg("deleteWebhook")
    ups = tg("getUpdates", offset=st.get("offset", 0), timeout=0,
             allowed_updates=["message", "callback_query"]) or []
    log("telegram: pendentes", wh.get("pending_update_count"), "recebidos", len(ups),
        [("cb:" + u["callback_query"].get("data", "")) if "callback_query" in u else "msg" for u in ups],
        "| ultimo erro:", wh.get("last_error_message"), "| filtro antigo:", wh.get("allowed_updates"))
    acoes, comandos = [], []
    for u in ups:
        st["offset"] = u["update_id"] + 1
        if "message" in u:
            cid = u["message"]["chat"]["id"]
            if not chat:
                chat = cid
                st["chat"] = cid
                tg_text(chat, "Oi! Sou o robô do Cadê Meu Pet. Vou te mandar aqui os pedidos para aprovar. 🧡")
            txt = (u["message"].get("text") or "").strip()
            if chat and cid == chat and txt.lower().startswith(("/voltou", "/encerrar")):
                comandos.append(txt)
        cq = u.get("callback_query")
        if cq and chat and cq["message"]["chat"]["id"] == chat:
            tg("answerCallbackQuery", callback_query_id=cq["id"])
            acoes.append(cq.get("data", ""))
    if not chat:
        log("Sem chat do Telegram ainda: mande uma mensagem pro bot.")
        save_state(st)
        return

    # ações sobre casos em aberto (botões dos reposts e comandos), sem depender do formulário
    resto = []
    for acao in acoes:
        t, _, s_id = acao.partition(":")
        if t in ("v", "e"):
            try:
                acao_caso(st, chat, t, s_id)
            except Exception as e:
                log("erro acao", acao, e)
                tg_text(chat, f"⚠️ Não consegui: {e}")
            save_state(st)
        else:
            resto.append(acao)
    acoes = resto
    for txt in comandos:
        try:
            comando(st, chat, txt)
        except Exception as e:
            log("erro comando", txt, e)
            tg_text(chat, f"⚠️ Não consegui: {e}")
        save_state(st)

    subs = {s["id"]: s for s in tally_submissions()}

    for acao in acoes:
        tipo, _, sid = acao.partition(":")
        caso = st["casos"].get(sid)
        if not caso or caso.get("status") != "aguardando" or sid not in subs:
            log("acao ignorada:", acao, "| caso existe:", bool(caso),
                "| status:", caso.get("status") if caso else None, "| no tally:", sid in subs)
            continue
        ans = answers(subs[sid])
        try:
            if tipo == "r":
                caso["status"] = "recusado"
                tg_drop_buttons(chat, caso.get("msg"), "❌ Recusado. Não vai ser publicado.")
            elif tipo == "c":
                caso["capa"] = caso.get("capa", 0) + 1
                caso.pop("ajuste", None)
                tg_drop_buttons(chat, caso.get("msg"))
                enviar_previa(st, chat, sid, ans)
            elif tipo == "a":
                tg("sendMessage", chat_id=chat, text="⏳ Publicando...", reply_to_message_id=caso.get("msg"))
                if ans["tipo"] == "voltou":
                    aprovar_voltou(st, chat, sid, ans)
                else:
                    aprovar_post(st, chat, sid, ans)
        except Exception as e:
            log("erro", sid, e)
            save_state(st)
            if caso.get("status") == "aguardando":
                tg_text(chat, f"⚠️ Erro no pedido {sid}: {e}\nOs botões continuam valendo, tente de novo depois.")
            else:
                tg_text(chat, f"✅ O pedido {sid} foi concluído, só o aviso que falhou. {caso.get('link', '')}")
        save_state(st)

    # 1b) enquadramento enviado por quem fez o pedido
    em_jogo = [k for k in subs if st["casos"].get(k, {"status": "aguardando"}).get("status") == "aguardando"]
    ajustes = ler_ajustes() if em_jogo else {}
    for sid in em_jogo:
        aj, caso = ajustes.get(sid), st["casos"].get(sid)
        if not aj or not caso or caso.get("ajuste_id") == aj["id"]:
            continue
        ans = answers(subs[sid])
        if ans["tipo"] == "voltou":
            continue
        try:
            foto = foto_do_ajuste(sid, ans, aj)
            if foto is None:
                caso["ajuste_id"] = aj["id"]
                tg_text(chat, f"📐 Pedido {sid}: a pessoa ajustou uma foto que não veio no pedido. Continua valendo a arte que já mandei.")
                save_state(st)
                continue
            tg_drop_buttons(chat, caso.get("msg"), "📐 Foto ajustada. Use a versão nova abaixo.")
            caso.update(ajuste_id=aj["id"], ajuste=aj["corte"], capa=foto)
            enviar_previa(st, chat, sid, ans)
        except Exception as e:
            log("erro ajuste", sid, e)
            tg_text(chat, f"⚠️ Erro ao refazer a arte do pedido {sid}: {e}")
        save_state(st)

    # 1c) avisos de "voltou" que não acharam o post: se agora dá pra ligar a um caso, manda a prévia (uma vez só)
    for sid in [k for k, c in st["casos"].items() if c.get("status") == "sem_post" and c.get("revisto") != 2 and k in subs]:
        caso, ans = st["casos"][sid], answers(subs[sid])
        caso["revisto"] = 2
        try:
            if achar_caso(st, ans) or (ans["v_foto"] and achar_caso(st, ans, ("solucionado", "encerrado"))):
                enviar_previa_voltou(st, chat, sid, ans)
        except Exception as e:
            log("erro ao rever aviso", sid, e)
        save_state(st)

    # 2) pedidos novos
    for sid, sub in sorted(subs.items(), key=lambda kv: kv[1].get("submittedAt", "")):
        if sid in st["casos"]:
            continue
        st["casos"][sid] = {"status": "novo"}
        ans = answers(sub)
        aj = ajustes.get(sid)
        try:
            foto = foto_do_ajuste(sid, ans, aj) if aj and ans["tipo"] != "voltou" else None
            if foto is not None:
                st["casos"][sid].update(ajuste_id=aj["id"], ajuste=aj["corte"], capa=foto)
            if ans["tipo"] == "voltou":
                enviar_previa_voltou(st, chat, sid, ans)
            else:
                enviar_previa(st, chat, sid, ans)
        except requests.RequestException as e:
            log("conexão caiu na prévia, tento de novo na próxima rodada:", sid, e)
            del st["casos"][sid]
        except Exception as e:
            log("erro previa", sid, e)
            st["casos"][sid] = {"status": "erro"}
            tg_text(chat, f"⚠️ Não consegui montar o pedido {sid}: {e}")
        save_state(st)

    # 2b) agenda de posts avulsos
    processar_agenda(st, chat)
    processar_reposts(st, chat)

    # 3) manter o agendamento vivo (GitHub pausa após 60 dias sem commits)
    hoje = datetime.now(timezone.utc).strftime("%Y-%m")
    if st.get("vivo") != hoje:
        st["vivo"] = hoje
    erro_antes = st.pop("erro", None)
    save_state(st)
    git_commit_push("atualiza estado")
    if erro_antes and erro_antes.get("seguidos", 0) >= 3 and chat:
        tg_text(chat, "✅ O robô voltou a funcionar.")


def registra_erro(e):
    """Falhas passageiras (rede, API fora do ar) não devem encher o e-mail do GitHub.
    Guarda o erro; só avisa no Telegram se repetir várias vezes seguidas."""
    try:
        st = load_state()
    except Exception as e2:
        log("estado ilegível, nada salvo:", e2)
        return
    seguidos = (st.get("erro") or {}).get("seguidos", 0) + 1
    st["erro"] = {"seguidos": seguidos, "msg": f"{type(e).__name__}: {e}"[:300],
                  "quando": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")}
    save_state(st)
    chat = os.environ.get("TELEGRAM_CHAT_ID") or st.get("chat")
    if seguidos in (3, 30, 360) and chat:
        try:
            tg_text(chat, f"⚠️ O robô falhou {seguidos} vezes seguidas.\nÚltimo erro: {st['erro']['msg']}")
        except Exception as e2:
            log("não consegui avisar:", e2)
    try:
        git_commit_push("erro do robo")
    except Exception as e2:
        log("não consegui salvar o erro:", e2)


def executa():
    try:
        main()
    except Exception as e:
        log("falha geral:", repr(e))
        registra_erro(e)


if __name__ == "__main__":
    executa()
