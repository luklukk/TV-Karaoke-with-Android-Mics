FROM debian:trixie-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends g++ libasound2-dev libssl-dev libpipewire-0.3-dev pkg-config
WORKDIR /src
COPY app/src/main/cpp/queue.h app/src/main/cpp/
COPY linux/receiver.cpp linux/alsa.h linux/core.h linux/panel.h linux/
RUN g++ -std=c++20 -O2 -Wall -Wextra -pthread -DROOMMIC_ALSA linux/receiver.cpp -lasound -lcrypto -o /roommic-alsa
RUN g++ -std=c++20 -O2 -Wall -Wextra -pthread -DROOMMIC_SHARED linux/receiver.cpp $(pkg-config --cflags --libs libpipewire-0.3 libcrypto) -o /roommic-linux

FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 libasound2 libstdc++6 pipewire-bin libpipewire-0.3-modules libspa-0.2-modules openssl ca-certificates iproute2 \
    && rm -rf /var/lib/apt/lists/* \
    && echo 'roommic:x:10001:' >> /etc/group \
    && echo 'roommic:x:10001:10001:RoomMic:/etc/roommic/data:/usr/sbin/nologin' >> /etc/passwd \
    && mkdir -p /run/roommic \
    && install -d -m 700 -o 10001 -g 10001 /etc/roommic/config /etc/roommic/data
WORKDIR /opt/roommic
COPY --from=build /roommic-linux /roommic-alsa ./
COPY linux/docker/routes.py ./
COPY linux/lan.py linux/daemon_state.py linux/manage.py linux/mic_bridge.py linux/web.py linux/VERSION ./
COPY linux/ui/index.html linux/ui/mixer.css linux/ui/mixer.js linux/ui/qr.js linux/ui/mic.html linux/ui/mic.css linux/ui/mic.js linux/ui/mic-worklet.js linux/ui/roommic.svg ui/
ARG REVISION=unknown
ENV HOME=/etc/roommic/data PYTHONDONTWRITEBYTECODE=1 ROOMMIC_DOCKER=1 ROOMMIC_REVISION=$REVISION
USER 10001:10001
ENTRYPOINT ["python3", "lan.py", "--service", "--no-mdns", "--port", "8080"]
