FROM python:3.12-slim
WORKDIR /app
RUN pip install fastapi uvicorn jinja2 pyyaml markdown
COPY app.py /app/
COPY docs_parser.py /app/
COPY templates/index.html /app/templates/
COPY static/ /app/static/
COPY config/ /app/config/
COPY data/ /app/data/
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
