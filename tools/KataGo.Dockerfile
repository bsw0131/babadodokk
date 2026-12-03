FROM python:3.12-slim-bookworm AS assets
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl unzip libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/katago
RUN curl -fsSL --retry 3 'https://github.com/lightvector/KataGo/releases/download/v1.18.1/katago-v1.18.1-eigenavx2-linux-x64.zip' -o release.zip \
 && echo '33e79780dbe3bf6ee859e16f64952cdfc90f7210c8f71ad978ffcba85ad20d79  release.zip' | sha256sum -c - \
 && unzip -q release.zip && rm release.zip \
 && executable="$(find . -maxdepth 2 -type f \( -iname '*.AppImage' -o -name 'katago' \) -print -quit)" \
 && test -n "$executable" && chmod +x "$executable" \
 && printf '%s\n' '#!/bin/sh' 'export APPIMAGE_EXTRACT_AND_RUN=1' "exec /opt/katago/${executable#./} \"\$@\"" > /usr/local/bin/katago \
 && chmod +x /usr/local/bin/katago \
 && katago version
RUN curl -fsSL --retry 3 'https://media.katagotraining.org/uploaded/networks/models/kata1/kata1-b6c96-s175395328-d26788732.txt.gz' -o model.txt.gz
ENV KATAGO_BIND=0.0.0.0 KATAGO_BINARY=/usr/local/bin/katago KATAGO_CONFIG=/opt/katago/analysis_example.cfg KATAGO_MODEL=/opt/katago/model.txt.gz
RUN test -f "$KATAGO_CONFIG"
COPY tools/katago_bridge.py /srv/katago_bridge.py
USER 65534:65534
CMD ["python", "-u", "/srv/katago_bridge.py"]
