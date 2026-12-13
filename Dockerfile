# Container for Hugging Face Spaces (Docker SDK). Render does not use this file.
FROM python:3.12-slim

# Spaces run the app as user 1000; give that user the app folder so SQLite and uploads can write.
RUN useradd -m -u 1000 user
USER user
ENV PATH="/home/user/.local/bin:$PATH"
WORKDIR /app

COPY --chown=user requirements.txt requirements.txt
RUN pip install --no-cache-dir --upgrade -r requirements.txt
COPY --chown=user . /app

EXPOSE 7860
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "7860"]
