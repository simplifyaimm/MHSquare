# Sandboxed HTML/GSAP motion renderer: renders LLM-written scenes frame-exactly to MP4.
# Runs on the internal (no-egress) network, read-only rootfs, non-root, resource-limited.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers HOME=/tmp

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg curl fonts-inter fonts-jetbrains-mono \
      fonts-noto-color-emoji fonts-noto-core \
 && rm -rf /var/lib/apt/lists/*

RUN pip install playwright==1.65.2 \
 && playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*

# Brand fonts (Style Profile v2.1): Oswald headlines, Poppins body; JetBrains Mono from Debian. Caveat handwriting;
# Roboto Slab headlines for the "notebook" look.
# Consolas is proprietary — the code font stack falls back to JetBrains Mono.
RUN mkdir -p /usr/share/fonts/brand && cd /usr/share/fonts/brand \
 && curl -fsSL -o Oswald.ttf "https://github.com/google/fonts/raw/main/ofl/oswald/Oswald%5Bwght%5D.ttf" \
 && curl -fsSL -o Caveat.ttf "https://github.com/google/fonts/raw/main/ofl/caveat/Caveat%5Bwght%5D.ttf" \
 && curl -fsSL -o RobotoSlab.ttf "https://github.com/google/fonts/raw/main/apache/robotoslab/RobotoSlab%5Bwght%5D.ttf" \
 && for w in Regular Medium SemiBold Bold; do \
      curl -fsSL -o "Poppins-$w.ttf" "https://github.com/google/fonts/raw/main/ofl/poppins/Poppins-$w.ttf"; \
    done \
 && fc-cache -f

# Vendored animation libraries — the page can never load anything from the network.
ARG GSAP=3.15.1
RUN mkdir -p /opt/runner/vendor && cd /opt/runner/vendor \
 && for f in gsap DrawSVGPlugin MotionPathPlugin TextPlugin SplitText; do \
      curl -fsSL "https://cdn.jsdelivr.net/npm/gsap@${GSAP}/dist/${f}.min.js" -o "${f}.min.js"; \
    done

COPY runner.py capture.py /opt/runner/
RUN useradd --uid 1001 --create-home render && mkdir -p /out && chown render /out && chmod 777 /out
USER render
WORKDIR /tmp
EXPOSE 8000
CMD ["python", "/opt/runner/runner.py"]
