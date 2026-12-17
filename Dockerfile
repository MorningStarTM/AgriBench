# One image, three containers: the farm, the agent's bridge and the
# owner's. They differ only in the command, because they are the same
# code wearing different keys.
#
# No pip install anywhere. The engine, the server and the bridge are
# standard library only; pygame is for the admin window and pillow for
# the sprite tools, and neither is reached by anything that runs here.
# That is why this image is a base image plus a copy and nothing else.

FROM python:3.11-slim

# Unbuffered, or the logs arrive in blocks and `docker compose logs -f`
# shows nothing for a minute after something has gone wrong.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Not root. Nothing here needs it, and the farm writes to exactly one
# place, which the compose file mounts as a volume.
RUN useradd --system --create-home --uid 10001 agribench

COPY --chown=agribench:agribench . /app

# runs/ holds the log, the save file and the three journals. The world is
# rebuilt by replaying the log, so this directory IS the farm: it is a
# named volume in docker-compose.yml for that reason.
RUN mkdir -p /app/runs && chown -R agribench:agribench /app/runs

USER agribench

# Both the farm and the bridges bind to 0.0.0.0 inside the container,
# because a container's localhost is its own. Compose publishes them to
# 127.0.0.1 on the host, so nothing is reachable from outside the
# machine. See docker-compose.yml.
EXPOSE 8731 8900 8901

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os,urllib.request; \
        urllib.request.urlopen('http://127.0.0.1:%s/health' \
        % os.environ.get('HEALTH_PORT','8731'), timeout=4)"

CMD ["python", "run.py", "server", "7"]
