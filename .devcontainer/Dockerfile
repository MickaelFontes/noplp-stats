FROM mcr.microsoft.com/devcontainers/python:3.15@sha256:6e261c4a01a94ab86485a6b9d08083c3e968ea51440c0c24b6efaa771c33312d

USER vscode
RUN pipx install git+https://github.com/python-poetry/poetry.git@07025d0628a2d7b3af9650cefef645bac5bbd290 #v2.5.3
USER root
RUN apt-get update && apt-get install -y --no-install-recommends chromium chromium-driver
