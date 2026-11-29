FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY server.py index.html ./
COPY assets ./assets
RUN useradd --uid 10002 --no-create-home --shell /usr/sbin/nologin fixture     && chown -R fixture:fixture /app
USER 10002:10002
EXPOSE 3000
CMD ["python", "server.py"]
