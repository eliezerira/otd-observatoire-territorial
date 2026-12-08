"""Génération du dossier PDF de l'observatoire.

Le serveur lance ce module dans un processus séparé :
    python -m otd.export_pdf <url_du_rapport> <fichier_pdf>
Un navigateur sans interface (Playwright) ouvre la page /rapport, attend que
les cartes et les graphiques soient dessinés, puis imprime la page en PDF.
Le processus séparé évite les conflits de boucle asyncio entre Uvicorn et
Playwright sous Windows, et isole un éventuel plantage du navigateur.

Navigateur : Chrome installé sur la machine par défaut (OTD_PDF_CHANNEL=chrome).
En production : `playwright install chromium` et OTD_PDF_CHANNEL vide.
"""

import os
import sys

from playwright.sync_api import sync_playwright

PIED_DE_PAGE = """
<div style="width:100%; font-family: Arial, sans-serif; font-size:8px; color:#4A5A70; padding:0 12mm;
            display:flex; justify-content:space-between;">
  <span>Observatoire territorial dynamique · données de démonstration fictives</span>
  <span>Page <span class="pageNumber"></span> / <span class="totalPages"></span></span>
</div>"""


def generer(url: str, sortie: str) -> None:
    canal = os.environ.get("OTD_PDF_CHANNEL", "chrome") or None
    with sync_playwright() as p:
        navigateur = p.chromium.launch(
            channel=canal, headless=True,
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],  # WebGL sans carte graphique
        )
        try:
            page = navigateur.new_page(viewport={"width": 1240, "height": 1754})
            page.goto(url, wait_until="networkidle", timeout=60_000)
            page.wait_for_function("window.otdPret === true", timeout=60_000)
            page.pdf(
                path=sortie, format="A4", print_background=True,
                margin={"top": "12mm", "bottom": "16mm", "left": "12mm", "right": "12mm"},
                display_header_footer=True, header_template="<span></span>", footer_template=PIED_DE_PAGE,
            )
        finally:
            navigateur.close()


if __name__ == "__main__":
    generer(sys.argv[1], sys.argv[2])
