#!/usr/bin/env sh
# Builds the Docker image that runs untrusted code (Python, Node.js, Java, C and C++).
docker build -t code-sandbox:latest -f src/sandbox/docker/Dockerfile.multi src/sandbox/docker