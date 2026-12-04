"""Test helpers: generate bank slip and QR images in memory with qrcode and Pillow."""
import io

import qrcode
from PIL import Image, ImageDraw, ImageFont

# A made-up payload shaped like a Thai slip verification QR (not a real transaction).
SLIP_PAYLOAD = "0041000600000101030040220014242082547BPM049885102TH9104ABCD"


def qr_image(data: str, box_size: int = 10) -> Image.Image:
    """Return an RGB image of a QR code holding ``data``."""
    qr = qrcode.QRCode(box_size=box_size, border=4)
    qr.add_data(data)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB")


def to_bytes(image: Image.Image, fmt: str = "PNG") -> bytes:
    """Encode a Pillow image as ``fmt`` bytes."""
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def slip_canvas(qr: Image.Image | None) -> Image.Image:
    """Return a large white phone-sized "slip" with small text, and ``qr`` in the bottom right."""
    canvas = Image.new("RGB", (1080, 1920), "white")
    draw = ImageDraw.Draw(canvas)
    lines = [
        "Transfer successful",
        "04 Dec 2026  12:30",
        "From  MR SOMCHAI J.   xxx-x-x1234-x",
        "To    NOODLE SHOP     xxx-x-x5678-x",
        "Amount  50.00 THB",
        "Fee     0.00 THB",
        "Ref  2026120412300000123",
    ]
    for i, line in enumerate(lines):
        draw.text((80, 200 + i * 90), line, fill="black")
    if qr is not None:
        canvas.paste(qr, (canvas.width - qr.width - 80, canvas.height - qr.height - 120))
    return canvas


def text_image(lines: list[str]) -> Image.Image:
    """Return a white image with ``lines`` drawn in a large font, one per row."""
    image = Image.new("RGB", (900, 110 * len(lines) + 40), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=40)
    for i, line in enumerate(lines):
        draw.text((30, 40 + i * 110), line, fill="black", font=font)
    return image


def slip_image(lines: list[str], qr_data: str | None = None) -> Image.Image:
    """Return ``text_image(lines)`` with a QR code holding ``qr_data`` added below the text."""
    text = text_image(lines)
    if qr_data is None:
        return text
    qr = qr_image(qr_data, box_size=4)
    image = Image.new("RGB", (text.width, text.height + qr.height + 40), "white")
    image.paste(text, (0, 0))
    image.paste(qr, (text.width - qr.width - 30, text.height))
    return image
