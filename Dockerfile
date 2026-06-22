FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY scanner.py viewer.py ./

EXPOSE 8111

CMD ["python3", "viewer.py"]
