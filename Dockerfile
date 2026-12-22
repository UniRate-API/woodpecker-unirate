# python:3.13-alpine, pinned by digest. The plugin uses only the standard library.
# Runs as root like most Woodpecker plugins, because the workspace volume is root-owned.
FROM python:3.13-alpine@sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e
COPY plugin.py /usr/local/bin/unirate-plugin
RUN chmod 0755 /usr/local/bin/unirate-plugin
ENTRYPOINT ["/usr/local/bin/unirate-plugin"]
