import React, { useEffect, useRef, useState } from 'react';
import maplibregl, { type Map as MapLibreMap, type Marker } from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';

export type VexaMapDriver = {
  user_id: string;
  username: string;
  phone?: string | null;
  is_online: boolean;
  location?: { latitude: number; longitude: number; recorded_at?: string | null; updated_at?: string | null } | null;
};

export type VexaMapPassengerLocation = {
  order_id: string;
  order_number: string;
  location: { latitude: number; longitude: number; updated_at?: string; age_seconds?: number; stale?: boolean };
};

type VexaMapProps = { cityCode?: string; drivers?: VexaMapDriver[]; passengerLocations?: VexaMapPassengerLocation[]; height?: number | string };
const OBOLENSK_CENTER: [number, number] = [37.23, 54.98];

export default function VexaMap({ drivers = [], passengerLocations = [], height = 430, cityCode = "obolensk" }: VexaMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const markersRef = useRef<Marker[]>([]);
  const passengerMarkersRef = useRef<Marker[]>([]);
  const [error, setError] = useState('');
  const centered = useRef(false);
  const [ready, setReady] = useState(false);
  const styleUrl = import.meta.env.VITE_VEXA_MAP_STYLE_URL?.trim() || '/maps/style.json';

  useEffect(() => {
    if (!styleUrl || !containerRef.current) return;
    centered.current = false;
    let map: MapLibreMap;
    try {
      map = new maplibregl.Map({
        container: containerRef.current,
        style: styleUrl,
        center: cityCode === "obolensk" ? OBOLENSK_CENTER : [0, 0],
        zoom: cityCode === "obolensk" ? 13 : 1,
      });
      mapRef.current = map;
      map.addControl(new maplibregl.NavigationControl(), 'top-right');
      map.on('load', () => { setReady(true); setError(''); });
      map.on('error', () => setError('Не удалось загрузить данные VEXA MAP. Проверьте URL стиля и доступность тайлов.'));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Ошибка запуска VEXA MAP');
      return;
    }
    return () => {
      markersRef.current.forEach(marker => marker.remove());
      markersRef.current = [];
      passengerMarkersRef.current.forEach(marker => marker.remove());
      passengerMarkersRef.current = [];
      mapRef.current = null;
      setReady(false);
      map.remove();
    };
  }, [styleUrl, cityCode]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || centered.current) return;
    const points = drivers.filter(d => d.is_online).map(d => d.location).concat(passengerLocations.map(p => p.location))
      .filter(loc => loc && Number.isFinite(loc.latitude) && Number.isFinite(loc.longitude) && Math.abs(loc.latitude) <= 90 && Math.abs(loc.longitude) <= 180);
    if (!points.length) return;
    const bounds = new maplibregl.LngLatBounds();
    for (const loc of points) if (loc) bounds.extend([loc.longitude, loc.latitude]);
    centered.current = true;
    map.fitBounds(bounds, {padding: 50, maxZoom: 14, duration: 0});
  }, [drivers, passengerLocations, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    markersRef.current.forEach(marker => marker.remove());
    markersRef.current = [];
    for (const driver of drivers) {
      const loc = driver.location;
      if (!driver.is_online || !loc || !Number.isFinite(loc.latitude) || !Number.isFinite(loc.longitude) ||
          Math.abs(loc.latitude) > 90 || Math.abs(loc.longitude) > 180) continue;
      const marker = new maplibregl.Marker({ color: '#54B6AA' })
        .setLngLat([loc.longitude, loc.latitude])
        .setPopup(new maplibregl.Popup().setText(driver.username || 'Водитель VEXA'))
        .addTo(map);
      markersRef.current.push(marker);
    }
    return () => { markersRef.current.forEach(marker => marker.remove()); markersRef.current = []; };
  }, [drivers, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    passengerMarkersRef.current.forEach(marker => marker.remove());
    passengerMarkersRef.current = [];
    for (const passenger of passengerLocations) {
      const loc = passenger.location;
      if (!loc || !Number.isFinite(loc.latitude) || !Number.isFinite(loc.longitude) ||
          Math.abs(loc.latitude) > 90 || Math.abs(loc.longitude) > 180) continue;
      const stale = Boolean(loc.stale);
      const marker = new maplibregl.Marker({ color: stale ? '#8A9298' : '#E5A33B' })
        .setLngLat([loc.longitude, loc.latitude])
        .setPopup(new maplibregl.Popup().setText(
          stale ? `Пассажир · заказ №${passenger.order_number} · последняя точка` : `Пассажир · заказ №${passenger.order_number} · онлайн`
        ))
        .addTo(map);
      passengerMarkersRef.current.push(marker);
    }
    return () => { passengerMarkersRef.current.forEach(marker => marker.remove()); passengerMarkersRef.current = []; };
  }, [passengerLocations, ready]);

  return <div style={{ position: 'relative', width: '100%', height, minHeight: 300, borderRadius: 12, overflow: 'hidden', background: 'var(--vexa-surface-2)' }}>
    <div ref={containerRef} style={{ width: '100%', height: '100%' }} />
    {!styleUrl && <div style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', padding: 24, textAlign: 'center' }}>
      VEXA MAP: задайте VITE_VEXA_MAP_STYLE_URL для подключения собственного сервера карт.
    </div>}
    {error && <div role="alert" style={{ position: 'absolute', bottom: 10, left: 10, right: 10, padding: 12, background: 'var(--vexa-surface)', color: 'var(--vexa-danger)' }}>{error}</div>}
  </div>;
}
