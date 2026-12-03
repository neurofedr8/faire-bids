FROM ghcr.io/neurofedr8/faire:latest

# Apptainer needs /etc/localtime (see the faire Dockerfile); drop once the faire image has it
RUN ln -sf /usr/share/zoneinfo/UTC /etc/localtime \
 && apk add --no-cache dcmtk --repository=https://dl-cdn.alpinelinux.org/alpine/edge/testing
