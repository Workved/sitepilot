"""The full item list of a material order as a PDF, for orders too long to
list in a WhatsApp message (more than MAX_ITEM_LINES items). Sent as the
document header of `material_order_new_list` / `material_delivery_tomorrow_list`.

Drawn with Pillow (already a dependency, no PDF library needed): A4 pages
at 150 dpi, a heading, the order details, then a numbered table.
"""

from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1240, 1754  # A4 at 150 dpi
MARGIN = 90
ROW = 58
INK, MUTED, RULE, BAND = (21, 23, 26), (96, 104, 114), (222, 225, 230), (246, 247, 249)


def _font(size: int):
    return ImageFont.load_default(size=size)


def _fit(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> str:
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…"


def order_items_pdf(*, order_code: str, project_name: str, site_address: str, delivery_label: str,
                    vendor_name: str, items: list[tuple[str, str, str, str]]) -> bytes:
    """`items`: (name, specification, quantity, unit) per line, in order."""
    title, body, small = _font(46), _font(26), _font(22)
    columns = ((MARGIN, "#"), (MARGIN + 60, "Material"), (MARGIN + 520, "Specification"), (WIDTH - MARGIN - 250, "Quantity"))
    pages: list[Image.Image] = []
    index = 0
    while index < len(items) or not pages:
        page = Image.new("RGB", (WIDTH, HEIGHT), "white")
        draw = ImageDraw.Draw(page)
        y = MARGIN
        if not pages:
            draw.text((MARGIN, y), f"Material order {order_code}", font=title, fill=INK)
            y += 80
            for label, value in (("Project", project_name), ("Site", site_address), ("Deliver on", delivery_label), ("Vendor", vendor_name)):
                draw.text((MARGIN, y), label, font=small, fill=MUTED)
                draw.text((MARGIN + 200, y), _fit(draw, value or "-", body, WIDTH - 2 * MARGIN - 200), font=body, fill=INK)
                y += 44
            y += 30
        draw.rectangle((MARGIN - 10, y, WIDTH - MARGIN + 10, y + ROW), fill=BAND)
        for x, heading in columns:
            draw.text((x, y + 16), heading, font=small, fill=MUTED)
        y += ROW
        while index < len(items) and y + ROW <= HEIGHT - MARGIN - 40:
            name, specification, quantity, unit = items[index]
            draw.text((columns[0][0], y + 15), str(index + 1), font=body, fill=MUTED)
            draw.text((columns[1][0], y + 15), _fit(draw, name, body, 440), font=body, fill=INK)
            draw.text((columns[2][0], y + 15), _fit(draw, specification or "-", body, 380), font=body, fill=INK)
            draw.text((columns[3][0], y + 15), _fit(draw, f"{quantity} {unit}", body, 250), font=body, fill=INK)
            draw.line((MARGIN - 10, y + ROW, WIDTH - MARGIN + 10, y + ROW), fill=RULE, width=2)
            y += ROW
            index += 1
        pages.append(page)
    for number, page in enumerate(pages, start=1):
        footer = f"Workved SiteOps · {order_code} · {len(items)} items" + (f" · page {number} of {len(pages)}" if len(pages) > 1 else "")
        ImageDraw.Draw(page).text((MARGIN, HEIGHT - MARGIN), footer, font=small, fill=MUTED)
    out = io.BytesIO()
    pages[0].save(out, format="PDF", save_all=True, append_images=pages[1:], resolution=150)
    return out.getvalue()
