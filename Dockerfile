FROM python:3.12-slim

WORKDIR /code

# The `file` program describes the uploaded files (app/utils/file_info.py); the slim image does not have it.
RUN apt-get update && apt-get install -y --no-install-recommends file && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Solo se copia lo necesario (así el .env nunca entra en la imagen)
COPY app ./app
COPY run.py .

EXPOSE 5000

# --host 0.0.0.0 es necesario para que el puerto sea accesible desde fuera del contenedor
CMD ["flask", "--app", "run", "run", "--host", "0.0.0.0", "--port", "5000"]
