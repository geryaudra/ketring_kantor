# Build context = akar repositori (agar libs/platform_kit ikut disalin)
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv/app
COPY services/recommendation/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY libs/platform_kit /srv/libs/platform_kit
COPY services/recommendation/ .
ENV PYTHONPATH=/srv/libs/platform_kit:/srv/app
RUN useradd -r appuser && mkdir -p /data && chown appuser /data
USER appuser
EXPOSE 5000
HEALTHCHECK --interval=5s --timeout=3s --retries=10 CMD python -c "import urllib.request as u;u.urlopen('http://127.0.0.1:5000/health',timeout=2)"
# 1 worker + banyak thread: state circuit breaker & konsumen event konsisten dalam satu proses
CMD ["gunicorn", "-w", "1", "--threads", "8", "-b", "0.0.0.0:5000", "wsgi:app"]
