FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN useradd --create-home analyst && mkdir -p data results && chown -R analyst:analyst /app
USER analyst
EXPOSE 8000
CMD ["sh", "-c", "python -m unittest discover -s tests -v && python src/pipeline.py && python -m http.server 8000 --bind 0.0.0.0 --directory results"]
