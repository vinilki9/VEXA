FROM python:3.12-slim
WORKDIR /app
COPY VEXA_MAP_Server/deployment147.py VEXA_MAP_Server/server.py VEXA_MAP_Server/vexa_map_server.py VEXA_MAP_Server/offline_packages.py VEXA_MAP_Server/road_hd.py VEXA_MAP_Server/interregional.py VEXA_MAP_Server/cell_overlay.py VEXA_MAP_Server/routing_shortcuts.py VEXA_MAP_Server/boundary_paths.py VEXA_MAP_Server/sequence_bundle.py VEXA_MAP_Server/sequence_turns.py VEXA_MAP_Server/timed_bundle.py VEXA_MAP_Server/timed_turns.py VEXA_MAP_Server/smart_eta.py /app/
EXPOSE 8090
USER 65534:65534
CMD ["python", "-u", "/app/deployment147.py"]
