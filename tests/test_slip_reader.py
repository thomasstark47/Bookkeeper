"""Tests for bot.services.slip_reader.decode_qr, using QR images generated in memory."""
import io
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
import pytest
import qrcode
from PIL import Image, ImageDraw, ImageFont

from bot.services import slip_reader
from bot.services.slip_reader import decode_qr, extract_slip_fields, run_ocr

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
    """Return a large white phone-sized "slip" with text, and ``qr`` in the bottom right."""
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


def test_decodes_qr_alone() -> None:
    assert decode_qr(to_bytes(qr_image("hello slip"))) == "hello slip"


@pytest.mark.parametrize("box_size", [1, 2, 3])
def test_decodes_small_qr_on_large_slip(box_size: int) -> None:
    image = slip_canvas(qr_image(SLIP_PAYLOAD, box_size=box_size))
    assert decode_qr(to_bytes(image)) == SLIP_PAYLOAD


def test_decodes_small_qr_on_slip_saved_as_jpeg() -> None:
    image = slip_canvas(qr_image(SLIP_PAYLOAD, box_size=3))
    assert decode_qr(to_bytes(image, "JPEG")) == SLIP_PAYLOAD


def test_strips_whitespace_around_text() -> None:
    assert decode_qr(to_bytes(qr_image("  ref-123 \n"))) == "ref-123"


def test_whitespace_only_qr_is_none() -> None:
    assert decode_qr(to_bytes(qr_image("   "))) is None


def test_slip_without_qr_is_none() -> None:
    assert decode_qr(to_bytes(slip_canvas(None))) is None


def test_blank_image_is_none() -> None:
    assert decode_qr(to_bytes(Image.new("RGB", (400, 400), "white"))) is None


@pytest.mark.parametrize("data", [b"", b"not an image", b"\x89PNG\r\n\x1a\n broken"])
def test_bytes_that_are_not_an_image_are_none(data: bytes) -> None:
    assert decode_qr(data) is None


class FakeDetector:
    """Stands in for cv2.QRCodeDetector; records each image and decodes only when ``accept`` says so."""

    def __init__(self, accept: Callable[[np.ndarray], bool], result: str = "found") -> None:
        self.accept = accept
        self.result = result
        self.seen: list[tuple[int, ...]] = []

    def detectAndDecode(self, image: np.ndarray) -> tuple[str, None, None]:  # OpenCV's name
        self.seen.append(image.shape)
        return (self.result if self.accept(image) else ""), None, None


def use_fake(monkeypatch: pytest.MonkeyPatch, fake: FakeDetector) -> None:
    monkeypatch.setattr(cv2, "QRCodeDetector", lambda: fake)


def test_tries_original_then_grayscale_then_upscale(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDetector(accept=lambda image: False)
    use_fake(monkeypatch, fake)

    assert decode_qr(to_bytes(Image.new("RGB", (30, 20), "white"))) is None
    factor = slip_reader.UPSCALE_FACTOR
    assert fake.seen == [(20, 30, 3), (20, 30), (20 * factor, 30 * factor)]


def test_falls_back_to_grayscale(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDetector(accept=lambda image: image.ndim == 2)
    use_fake(monkeypatch, fake)

    assert decode_qr(to_bytes(Image.new("RGB", (30, 20), "white"))) == "found"
    assert fake.seen == [(20, 30, 3), (20, 30)]


def test_falls_back_to_upscale(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDetector(accept=lambda image: image.shape[0] > 20, result=" upscaled \n")
    use_fake(monkeypatch, fake)

    assert decode_qr(to_bytes(Image.new("RGB", (30, 20), "white"))) == "upscaled"
    assert len(fake.seen) == 3


def test_detector_error_moves_to_next_candidate(monkeypatch: pytest.MonkeyPatch) -> None:
    class RaisingOnColour(FakeDetector):
        def detectAndDecode(self, image: np.ndarray) -> tuple[str, None, None]:
            if image.ndim == 3:
                raise cv2.error("detector failed")
            return super().detectAndDecode(image)

    use_fake(monkeypatch, RaisingOnColour(accept=lambda image: True))

    assert decode_qr(to_bytes(Image.new("RGB", (30, 20), "white"))) == "found"


# --- run_ocr ---------------------------------------------------------------

FIXTURE_SLIPS = Path(__file__).parent / "fixtures" / "slips"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def text_image(lines: list[str]) -> Image.Image:
    """Return a white image with ``lines`` drawn in a large font, one per row."""
    image = Image.new("RGB", (900, 110 * len(lines) + 40), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=40)
    for i, line in enumerate(lines):
        draw.text((30, 40 + i * 110), line, fill="black", font=font)
    return image


def test_run_ocr_reads_lines_top_to_bottom() -> None:
    lines = run_ocr(to_bytes(text_image(["Amount 1,250.00 THB", "04/12/2026 12:30"])))

    assert len(lines) == 2
    assert "1,250.00" in lines[0]
    assert "04/12/2026" in lines[1]


def test_run_ocr_reuses_one_engine() -> None:
    run_ocr(to_bytes(text_image(["one"])))
    engine = slip_reader._ocr_engine()
    run_ocr(to_bytes(text_image(["two"])))

    assert slip_reader._ocr_engine() is engine


def test_run_ocr_on_blank_image_is_empty() -> None:
    assert run_ocr(to_bytes(Image.new("RGB", (200, 200), "white"))) == []


@pytest.mark.parametrize("data", [b"", b"not an image"])
def test_run_ocr_on_bytes_that_are_not_an_image_is_empty(data: bytes) -> None:
    assert run_ocr(data) == []


def fixture_slips() -> list[Path]:
    """Return the slip images in tests/fixtures/slips/ (git-ignored; real slips stay local)."""
    if not FIXTURE_SLIPS.is_dir():
        return []
    return sorted(p for p in FIXTURE_SLIPS.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)


@pytest.mark.skipif(not fixture_slips(), reason="no slip images in tests/fixtures/slips/")
@pytest.mark.parametrize("path", fixture_slips(), ids=lambda p: p.name)
def test_local_slip_fixture(path: Path) -> None:
    """Run OCR on a real slip kept locally; use `pytest -s` to see what was read."""
    lines = run_ocr(path.read_bytes())
    fields = extract_slip_fields(lines)
    print(f"\n{path.name}: qr={decode_qr(path.read_bytes())!r} {fields!r}")

    assert lines, "OCR found no text"
    assert fields.amount is not None and fields.amount > 0, "no amount found"
