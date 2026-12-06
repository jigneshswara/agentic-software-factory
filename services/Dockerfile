# Agent runtime image for Amazon Bedrock AgentCore Runtime (linux/arm64).
# Build context is the repository root so the app templates are included.
FROM public.ecr.aws/docker/library/python:3.13-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    ASF_TEMPLATES_DIR=/app/templates

COPY services/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt "aws-opentelemetry-distro>=0.10"

COPY services/factory ./factory
COPY templates ./templates

RUN useradd --uid 1000 --create-home agent && chown -R agent /app
USER agent
EXPOSE 8080

# opentelemetry-instrument sends traces to AgentCore Observability.
CMD ["opentelemetry-instrument", "python", "-m", "factory.runtime_app"]
