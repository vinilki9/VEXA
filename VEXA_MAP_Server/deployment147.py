"""Shared ordinary HTTP deployment. Experimental v3/v4/v5 remain explicit local pilots."""
from contextlib import closing
from offline_packages import experimental_graph
from server import Store, Pack, REGIONS, HTTPServer, coords, dbopen
from vexa_map_server import MapStore, main as map_main

class DeploymentStore(MapStore):
    """Keep the deployed tile/download contract, reuse the tested road graph service."""
    def __init__(self, mbtiles='', places='', osrm_url='', offline_downloads=False):
        super().__init__(mbtiles, places, osrm_url, offline_downloads)
        aliases = {alias: rid for rid, (local, _) in REGIONS.items() for alias in (rid, local)}
        packs = {}
        for path in self.packages:
            with closing(dbopen(path)) as db:
                meta = dict(db.execute('SELECT name,value FROM metadata'))
            if experimental_graph(meta):
                raise ValueError('Экспериментальный граф: используйте отдельный локальный --routing-set')
            if meta.get('format') != 'pbf' or not meta.get('vexa_region_id'):
                if meta.get('vexa_navigation_schema') in ('v1', 'v2'):
                    raise ValueError('Графу требуется PBF и идентификатор региона')
                continue
            rid = aliases.get(meta['vexa_region_id'])
            if rid is None:
                if meta.get('vexa_navigation_schema') in ('v1', 'v2'):
                    raise ValueError('Неизвестный регион графа')
                continue
            if rid in packs:
                raise ValueError('Дублирующийся регион карт: '+rid)
            pack = Pack(rid, path)
            if meta.get('vexa_navigation_schema') in ('v1', 'v2') and not pack.route:
                raise ValueError('Неполный дорожный граф: '+rid)
            packs[rid] = pack
        self.graph = Store(None, osrm_url, explicit_packs=packs)

    @property
    def routing_configured(self):
        return bool(self.graph.osrm) or any(p.route for p in self.graph.active())

    @property
    def search_ready(self):
        return super().search_ready or any(p.search for p in self.graph.active())

    def search(self, query):
        if not query.strip() or len(query) > 160:
            return []
        if super().search_ready:
            return super().search(query)
        return self.graph.search(query)

    def details(self, *bounds):
        return self.graph.details(*bounds)

    def ensure_graph_unchanged(self):
        if any(not p.unchanged() for p in self.graph.packs.values() if p.route):
            raise RuntimeError('Граф изменён: перезапустите MAP Server')

    def route(self, start_lat, start_lon, end_lat, end_lon):
        self.ensure_graph_unchanged()
        return self.graph.route(coords(start_lat, start_lon), coords(end_lat, end_lon))

    def eta(self, start_lat, start_lon, end_lat, end_lon):
        self.ensure_graph_unchanged()
        return self.graph.eta(coords(start_lat, start_lon), coords(end_lat, end_lon))

def main():
    map_main(DeploymentStore, HTTPServer)

if __name__ == '__main__':
    main()
