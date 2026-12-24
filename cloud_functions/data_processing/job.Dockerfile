# TODO: Delete in TECH-3780, which removes the old Cloud Function infrastructure once the workflow is complete.

# Use the official Python base image
FROM python:3.13-slim

# Set environment vars
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Poetry specific vars
ENV POETRY_NO_INTERACTION=1 \
  POETRY_VIRTUALENVS_CREATE=false \
  POETRY_CACHE_DIR='/var/cache/pypoetry' \
  POETRY_HOME='/usr/local'

# Install OS dependencies
RUN apt-get update && apt-get install -y \
  g++ \
  gcc \
  git \
  libgdal-dev \
  libgeos-dev \
  libproj-dev \
  libspatialindex-dev \
  python3-dev \
  unzip \
  curl \
  && rm -rf /var/lib/apt/lists/*

# Install Poetry
ARG POETRY_VERSION=2.2.1
ARG POETRY_EXPORT_VERSION=1.9.0

RUN python -m pip install --upgrade pip \
 && python -m pip install "poetry==${POETRY_VERSION}" "poetry-plugin-export==${POETRY_EXPORT_VERSION}" \
 && poetry --version


# Set working directory
WORKDIR /app

COPY poetry.lock pyproject.toml ./

# Export requirements and install
RUN poetry export -f requirements.txt --without-hashes -o requirements.txt

RUN pip install --upgrade pip && \
    pip install -r ./requirements.txt

COPY src/ ./src/
COPY job_main.py ./main.py

# Ensure Python can import from /app/src
ENV PYTHONPATH="/app/src"

# For Jobs: run the script and exit
CMD ["python", "main.py"]
