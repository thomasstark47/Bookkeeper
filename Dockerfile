FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# rapidocr-onnxruntime depends on the GUI opencv-python, whose cv2 needs X11/GL
# libraries that python:3.12-slim lacks. Keep only the headless build instead.
RUN pip uninstall -y opencv-python \
    && pip install --no-cache-dir --no-deps --force-reinstall opencv-python-headless

COPY . .

CMD ["python", "-m", "bot"]
