FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN useradd --create-home analyst && mkdir -p data results && chown -R analyst:analyst /app
USER analyst
EXPOSE 8000
CMD ["python", "src/serve.py"]
