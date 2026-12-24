"""Gera docs/cartaz/index.html (página única, sem dependências externas) a partir de modelo.html."""
import base64, pathlib
AQUI = pathlib.Path(__file__).parent
RAIZ = AQUI.parent
A = RAIZ / "assets"
QR = pathlib.Path("/tmp/qrjs/node_modules/qrcode-generator/dist/qrcode.js")
if not QR.exists():
    QR = AQUI / "qrcode.js"

def b64(p):
    return base64.b64encode(pathlib.Path(p).read_bytes()).decode()

def face(nome, arq, peso):
    return f"@font-face{{font-family:'{nome}';src:url(data:font/woff2;base64,{b64(A/arq)}) format('woff2');font-weight:{peso};font-display:block}}"

fontes = face("Anton", "anton-latin-400-normal.woff2", 400) + face("Lato", "lato-latin-700-normal.woff2", 700) + face("Lato", "lato-latin-900-normal.woff2", 900) + face("Lato", "lato-latin-400-normal.woff2", 400) + face("Paytone", "paytone-one-latin-400-normal.woff2", 400)
html = (AQUI / "modelo.html").read_text(encoding="utf-8")
html = html.replace("%%FONTS%%", fontes).replace("%%QRJS%%", QR.read_text(encoding="utf-8")).replace("%%LOGO%%", "data:image/png;base64," + b64(A / "logo_pb.png"))
saida = RAIZ / "docs" / "cartaz" / "index.html"
saida.parent.mkdir(parents=True, exist_ok=True)
saida.write_text(html, encoding="utf-8")
print(saida, len(html) // 1024, "KB")
