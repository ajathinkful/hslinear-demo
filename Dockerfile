FROM python:3.12-slim

WORKDIR /app

# Install poetry
RUN pip install poetry

# Copy dependency files first (layer caching — only reinstalls if these change)
COPY pyproject.toml poetry.lock ./

# Install dependencies without creating a virtualenv inside container
RUN poetry config virtualenvs.create false \
    && poetry install --no-root --no-interaction

# Copy the rest of the app
COPY . .

# Run the app
CMD ["uvicorn", "app.main:api_app", "--host", "0.0.0.0", "--port", "8080"]