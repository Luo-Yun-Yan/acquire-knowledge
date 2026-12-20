FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SHIZHI_DATA_DIR=/var/lib/shizhi

WORKDIR /app

# RapidOCR/onnxruntime/OpenCV 运行库；数据仍只写在 /var/lib/shizhi 数据卷。
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home --uid 10001 shizhi \
    && mkdir -p /var/lib/shizhi \
    && chown -R shizhi:shizhi /var/lib/shizhi

COPY --chown=shizhi:shizhi app.py icon.png icon.ico ./
COPY --chown=shizhi:shizhi .streamlit ./.streamlit
COPY --chown=shizhi:shizhi static ./static

USER shizhi
EXPOSE 8501
VOLUME ["/var/lib/shizhi"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4).read()" || exit 1

CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]
