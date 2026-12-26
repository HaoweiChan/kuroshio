"""Installable web app resources, relative to the generated site's mount point."""

import json
from importlib import resources
from pathlib import Path

ASSETS = resources.files("kuroshio.site").joinpath("pwa")


def write_assets(root: Path, lang: str) -> None:
    icons = [
        {"src": file, "sizes": f"{size}x{size}", "type": "image/png", "purpose": purpose}
        for file, size, purpose in (
            ("icon-192.png", 192, "any"),
            ("icon-512.png", 512, "any"),
            ("maskable-512.png", 512, "maskable"),
        )
    ]
    for name in ["install.js", "sw.js", "apple-touch-icon.png", *(i["src"] for i in icons)]:
        (root / name).write_bytes(ASSETS.joinpath(name).read_bytes())
    manifest = {
        "id": "./",
        "name": "Kuroshio 黑潮" if lang == "zh" else "Kuroshio",
        "short_name": "Kuroshio",
        "lang": "zh-Hant" if lang == "zh" else "en",
        "display": "standalone",
        "scope": "./",
        "start_url": "./index.html",
        "theme_color": "#111214",
        "background_color": "#111214",
        "icons": icons,
    }
    (root / "manifest.webmanifest").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")


def head(site: str) -> str:
    return (
        f"<link rel='manifest' href='{site}manifest.webmanifest'>"
        f"<link rel='apple-touch-icon' sizes='180x180' href='{site}apple-touch-icon.png'>"
        "<meta name='theme-color' content='#111214'>"
        "<meta name='mobile-web-app-capable' content='yes'>"
        "<meta name='apple-mobile-web-app-capable' content='yes'>"
        "<meta name='apple-mobile-web-app-title' content='Kuroshio'>"
        f"<script defer src='{site}install.js'></script>"
    )


def install(labels: dict, switch: str) -> str:
    return (
        "<div class='app-tools'>"
        "<button id='install-app' type='button' aria-haspopup='dialog' hidden>"
        "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2' "
        "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
        "<path d='M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4'/></svg>"
        f"{labels['install']}</button>{switch}</div>"
        "<dialog id='install-help' aria-labelledby='install-label'>"
        f"<h2 id='install-label'>{labels['install_title']}</h2>"
        f"<p><b>Android · Chrome</b>{labels['install_android']}</p>"
        f"<p><b>iPhone · Safari</b>{labels['install_ios']}</p>"
        f"<p>{labels['install_network']}</p>"
        f"<form method='dialog'><button>{labels['install_close']}</button></form></dialog>"
    )
