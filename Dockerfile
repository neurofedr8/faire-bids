FROM ghcr.io/neurofedr8/faire:latest

RUN apk add --no-cache dcmtk --repository=https://dl-cdn.alpinelinux.org/alpine/edge/testing
