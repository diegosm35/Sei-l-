"""Gerador de ícone vetorial/bitmap de alta resolução para o CEEP Horário."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


def generate_app_icon(ico_path: str | Path, png_path: str | Path | None = None) -> Path:
    """Cria um ícone moderno em estilo calendário/grade azul-índigo para o CEEP Horário."""
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Fundo arredondado com degradê simulado (camadas)
    pad = 14
    draw.rounded_rectangle([pad, pad, size - pad, size - pad], radius=48, fill=(30, 58, 138, 255))
    draw.rounded_rectangle([pad + 4, pad + 4, size - pad - 4, size - pad - 4], radius=44, fill=(37, 99, 235, 255))

    # Faixa superior (cabeçalho de calendário)
    draw.rounded_rectangle([pad + 18, pad + 20, size - pad - 18, pad + 72], radius=16, fill=(15, 23, 42, 235))

    # Argolas do topo
    for cx in (82, 174):
        draw.rounded_rectangle([cx - 8, pad + 6, cx + 8, pad + 38], radius=6, fill=(248, 250, 252, 255))

    # Área branca da grade de horários
    draw.rounded_rectangle([pad + 18, pad + 82, size - pad - 18, size - pad - 20], radius=18, fill=(248, 250, 252, 255))

    # Células coloridas representando aulas geminadas sem choque
    gx0, gy0 = pad + 34, pad + 98
    col_w = 54
    row_h = 34
    gap = 8

    # Coluna 1: aula geminada (bloco duplo azul-esmeralda)
    draw.rounded_rectangle([gx0, gy0, gx0 + col_w, gy0 + row_h * 2 + gap], radius=10, fill=(16, 185, 129, 255))
    draw.rounded_rectangle([gx0, gy0 + (row_h + gap) * 2, gx0 + col_w, gy0 + row_h * 3 + gap * 2], radius=10, fill=(203, 213, 225, 255))

    # Coluna 2: aula simples + bloco geminado âmbar
    c2 = gx0 + col_w + gap
    draw.rounded_rectangle([c2, gy0, c2 + col_w, gy0 + row_h], radius=10, fill=(59, 130, 246, 255))
    draw.rounded_rectangle([c2, gy0 + row_h + gap, c2 + col_w, gy0 + row_h * 3 + gap * 2], radius=10, fill=(245, 158, 11, 255))

    # Coluna 3: bloco geminado violeta + aula simples
    c3 = c2 + col_w + gap
    draw.rounded_rectangle([c3, gy0, c3 + col_w, gy0 + row_h * 2 + gap], radius=10, fill=(124, 58, 237, 255))
    draw.rounded_rectangle([c3, gy0 + (row_h + gap) * 2, c3 + col_w, gy0 + row_h * 3 + gap * 2], radius=10, fill=(14, 165, 233, 255))

    # Texto "CEEP" no cabeçalho escuro
    try:
        font = ImageFont.truetype("segoeuib.ttf", 28)
    except Exception:
        font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), "CEEP", font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(((size - tw) // 2, pad + 30 + (34 - th) // 2), "CEEP", fill=(255, 255, 255, 255), font=font)

    ico_path = Path(ico_path)
    ico_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(ico_path), format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])

    if png_path is not None:
        png_p = Path(png_path)
        png_p.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(png_p), format="PNG")

    return ico_path
