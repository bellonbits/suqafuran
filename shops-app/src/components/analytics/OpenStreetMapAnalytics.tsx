import React, { useEffect, useRef, useState } from 'react';
import { MapPin, Layers, Filter, Compass, Info, CheckCircle2 } from 'lucide-react';

interface GeoNode {
  city: string;
  country: string;
  region: string;
  lat: number;
  lng: number;
  shops_count: number;
  listings_count: number;
  active_buyers_index: number;
  inquiries_count: number;
}

interface OpenStreetMapAnalyticsProps {
  data?: {
    center?: [number, number];
    zoom?: number;
    cities?: GeoNode[];
    country_totals?: Record<string, number>;
  };
  selectedCity?: string | null;
  onSelectCity?: (city: string | null) => void;
  className?: string;
}

export function OpenStreetMapAnalytics({
  data,
  selectedCity,
  onSelectCity,
  className = '',
}: OpenStreetMapAnalyticsProps) {
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapInstanceRef = useRef<any>(null);
  const markersRef = useRef<any[]>([]);

  const [activeLayer, setActiveLayer] = useState<'all' | 'buyers' | 'sellers' | 'listings' | 'inquiries'>('all');
  const [mapLoaded, setMapLoaded] = useState(false);

  const defaultCities: GeoNode[] = [
    { city: 'Nairobi', country: 'Kenya', region: 'Central', lat: -1.286389, lng: 36.817223, shops_count: 0, listings_count: 0, active_buyers_index: 0, inquiries_count: 0 },
    { city: 'Mombasa', country: 'Kenya', region: 'Coast', lat: -4.043477, lng: 39.668206, shops_count: 0, listings_count: 0, active_buyers_index: 0, inquiries_count: 0 },
    { city: 'Kisumu', country: 'Kenya', region: 'Western', lat: -0.091702, lng: 34.767956, shops_count: 0, listings_count: 0, active_buyers_index: 0, inquiries_count: 0 },
    { city: 'Nakuru', country: 'Kenya', region: 'Rift Valley', lat: -0.303099, lng: 36.080025, shops_count: 0, listings_count: 0, active_buyers_index: 0, inquiries_count: 0 },
    { city: 'Eldoret', country: 'Kenya', region: 'Rift Valley', lat: 0.514277, lng: 35.269779, shops_count: 0, listings_count: 0, active_buyers_index: 0, inquiries_count: 0 },
    { city: 'Garissa', country: 'Kenya', region: 'North Eastern', lat: -0.453229, lng: 39.646011, shops_count: 0, listings_count: 0, active_buyers_index: 0, inquiries_count: 0 },
    { city: 'Mogadishu', country: 'Somalia', region: 'Banaadir', lat: 2.046934, lng: 45.318161, shops_count: 0, listings_count: 0, active_buyers_index: 0, inquiries_count: 0 },
    { city: 'Hargeisa', country: 'Somaliland', region: 'Maroodi Jeex', lat: 9.562389, lng: 44.077011, shops_count: 0, listings_count: 0, active_buyers_index: 0, inquiries_count: 0 },
    { city: 'Kismayo', country: 'Somalia', region: 'Jubbada Hoose', lat: -0.358179, lng: 42.545368, shops_count: 0, listings_count: 0, active_buyers_index: 0, inquiries_count: 0 },
    { city: 'Bosaso', country: 'Somalia', region: 'Bari', lat: 11.284206, lng: 49.181625, shops_count: 0, listings_count: 0, active_buyers_index: 0, inquiries_count: 0 },
  ];

  const cities = data?.cities && data.cities.length > 0 ? data.cities : defaultCities;

  // Dynamically load Leaflet CSS/JS only when this map analytics component mounts
  useEffect(() => {
    let checkInterval: any = null;
    let cancelled = false;

    const ensureLeafletAssets = () => {
      if (typeof document === 'undefined') return;
      if (!document.getElementById('leaflet-css-cdn')) {
        const link = document.createElement('link');
        link.id = 'leaflet-css-cdn';
        link.rel = 'stylesheet';
        link.href = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';
        link.integrity = 'sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=';
        link.crossOrigin = '';
        document.head.appendChild(link);
      }
      if (!(window as any).L && !document.getElementById('leaflet-js-cdn')) {
        const script = document.createElement('script');
        script.id = 'leaflet-js-cdn';
        script.src = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
        script.integrity = 'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=';
        script.crossOrigin = '';
        script.async = true;
        document.head.appendChild(script);
      }
    };

    ensureLeafletAssets();

    const initMap = () => {
      if (cancelled) return false;
      const L = (window as any).L;
      if (!L || !mapContainerRef.current) return false;

      if (!mapInstanceRef.current) {
        const center = data?.center || [-0.2, 40.5];
        const zoom = data?.zoom || 5;

        const map = L.map(mapContainerRef.current, {
          center,
          zoom,
          zoomControl: false,
          scrollWheelZoom: false,
        });

        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
          attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
          maxZoom: 18,
        }).addTo(map);

        L.control.zoom({ position: 'bottomright' }).addTo(map);

        mapInstanceRef.current = map;
        setMapLoaded(true);
      }
      return true;
    };

    if (!initMap()) {
      checkInterval = setInterval(() => {
        if (initMap()) {
          clearInterval(checkInterval);
        }
      }, 200);
    }

    return () => {
      cancelled = true;
      if (checkInterval) clearInterval(checkInterval);
      if (mapInstanceRef.current) {
        mapInstanceRef.current.remove();
        mapInstanceRef.current = null;
      }
    };
  }, []);

  // Update Markers based on active layer & selected city
  useEffect(() => {
    const L = (window as any).L;
    const map = mapInstanceRef.current;
    if (!L || !map) return;

    // Remove existing markers
    markersRef.current.forEach((m) => map.removeLayer(m));
    markersRef.current = [];

    cities.forEach((node) => {
      let metricValue = node.listings_count;
      let color = '#f97316'; // orange default

      if (activeLayer === 'buyers') {
        metricValue = node.active_buyers_index;
        color = '#3b82f6'; // blue
      } else if (activeLayer === 'sellers') {
        metricValue = node.shops_count;
        color = '#10b981'; // emerald
      } else if (activeLayer === 'inquiries') {
        metricValue = node.inquiries_count;
        color = '#8b5cf6'; // purple
      }

      const isSelected = selectedCity === node.city;
      const radius = Math.max(12, Math.min(35, Math.sqrt(metricValue) * 2.2));

      const circle = L.circleMarker([node.lat, node.lng], {
        radius: isSelected ? radius + 5 : radius,
        fillColor: isSelected ? '#ea580c' : color,
        color: isSelected ? '#ffffff' : '#ffffff',
        weight: isSelected ? 3 : 2,
        opacity: 0.95,
        fillOpacity: isSelected ? 0.85 : 0.65,
      });

      const popupContent = `
        <div style="font-family: system-ui, -apple-system, sans-serif; font-size: 13px; line-height: 1.4; min-width: 170px; padding: 4px;">
          <div style="font-weight: 700; font-size: 14px; margin-bottom: 4px; color: #0f172a;">
            ${node.city}, ${node.country}
          </div>
          <div style="color: #64748b; font-size: 11px; margin-bottom: 8px;">Region: ${node.region}</div>
          <div style="display: flex; justify-content: space-between; margin-bottom: 3px;">
            <span style="color: #475569;">Active Listings:</span>
            <span style="font-weight: 600; color: #0f172a;">${node.listings_count}</span>
          </div>
          <div style="display: flex; justify-content: space-between; margin-bottom: 3px;">
            <span style="color: #475569;">Verified Shops:</span>
            <span style="font-weight: 600; color: #10b981;">${node.shops_count}</span>
          </div>
          <div style="display: flex; justify-content: space-between; margin-bottom: 3px;">
            <span style="color: #475569;">Buyer Activity:</span>
            <span style="font-weight: 600; color: #3b82f6;">${node.active_buyers_index}</span>
          </div>
          <div style="display: flex; justify-content: space-between;">
            <span style="color: #475569;">Inquiries:</span>
            <span style="font-weight: 600; color: #8b5cf6;">${node.inquiries_count}</span>
          </div>
        </div>
      `;

      circle.bindPopup(popupContent);
      circle.on('click', () => {
        if (onSelectCity) {
          onSelectCity(isSelected ? null : node.city);
        }
      });

      circle.addTo(map);
      markersRef.current.push(circle);
    });
  }, [cities, activeLayer, selectedCity, mapLoaded]);

  // Handle flyTo when selectedCity changes
  const handleCityClick = (city: GeoNode) => {
    if (onSelectCity) {
      onSelectCity(selectedCity === city.city ? null : city.city);
    }
    if (mapInstanceRef.current) {
      mapInstanceRef.current.flyTo([city.lat, city.lng], 8, { duration: 1.2 });
    }
  };

  const resetView = () => {
    if (onSelectCity) onSelectCity(null);
    if (mapInstanceRef.current) {
      mapInstanceRef.current.flyTo(data?.center || [-0.2, 40.5], data?.zoom || 5, { duration: 1 });
    }
  };

  return (
    <div className={`bg-white dark:bg-neutral-900 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-sm overflow-hidden ${className}`}>
      {/* Map Header & Filter Controls */}
      <div className="p-4 sm:p-5 border-b border-slate-200 dark:border-neutral-800 flex flex-col md:flex-row md:items-center justify-between gap-3 bg-slate-50/50 dark:bg-neutral-900/50">
        <div>
          <div className="flex items-center gap-2">
            <MapPin className="w-5 h-5 text-orange-600 dark:text-orange-400" />
            <h3 className="font-semibold text-slate-900 dark:text-white text-base">
              Geographic Intelligence (OpenStreetMap)
            </h3>
            <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-400">
              East Africa Live
            </span>
          </div>
          <p className="text-xs text-slate-500 dark:text-neutral-400 mt-1">
            Real-time hub distribution across Kenya, Somalia, and Somaliland. Click any node to drill down.
          </p>
        </div>

        {/* Layer Toggles */}
        <div className="flex items-center gap-1.5 overflow-x-auto bg-white dark:bg-neutral-800 p-1 rounded-lg border border-slate-200 dark:border-neutral-700">
          <button
            onClick={() => setActiveLayer('all')}
            className={`px-2.5 py-1 text-xs font-medium rounded-md transition-colors ${
              activeLayer === 'all'
                ? 'bg-orange-600 text-white shadow-sm'
                : 'text-slate-600 dark:text-neutral-300 hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            All Listings
          </button>
          <button
            onClick={() => setActiveLayer('buyers')}
            className={`px-2.5 py-1 text-xs font-medium rounded-md transition-colors ${
              activeLayer === 'buyers'
                ? 'bg-blue-600 text-white shadow-sm'
                : 'text-slate-600 dark:text-neutral-300 hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            Buyers
          </button>
          <button
            onClick={() => setActiveLayer('sellers')}
            className={`px-2.5 py-1 text-xs font-medium rounded-md transition-colors ${
              activeLayer === 'sellers'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-slate-600 dark:text-neutral-300 hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            Verified Shops
          </button>
          <button
            onClick={() => setActiveLayer('inquiries')}
            className={`px-2.5 py-1 text-xs font-medium rounded-md transition-colors ${
              activeLayer === 'inquiries'
                ? 'bg-purple-600 text-white shadow-sm'
                : 'text-slate-600 dark:text-neutral-300 hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            Inquiries
          </button>
        </div>
      </div>

      {/* Map Canvas and Side Hubs List */}
      <div className="grid grid-cols-1 lg:grid-cols-4">
        {/* Leaflet Canvas Container */}
        <div className="lg:col-span-3 relative h-[380px] sm:h-[440px] bg-slate-100 dark:bg-neutral-950">
          <div ref={mapContainerRef} className="w-full h-full z-0" />

          {/* Reset Zoom Button */}
          <button
            onClick={resetView}
            className="absolute top-3 right-3 z-[400] flex items-center gap-1.5 px-3 py-1.5 bg-white/95 dark:bg-neutral-900/95 backdrop-blur-sm border border-slate-200 dark:border-neutral-700 rounded-lg text-xs font-medium text-slate-700 dark:text-neutral-200 shadow-md hover:bg-white dark:hover:bg-neutral-800 transition-all"
          >
            <Compass className="w-3.5 h-3.5 text-orange-600" />
            Reset Map
          </button>

          {/* Map Layer Legend Overlay */}
          <div className="absolute bottom-3 left-3 z-[400] bg-white/90 dark:bg-neutral-900/90 backdrop-blur-sm border border-slate-200 dark:border-neutral-800 p-2.5 rounded-lg shadow-sm text-xs space-y-1">
            <div className="font-semibold text-slate-800 dark:text-neutral-200 mb-1">Active Metric:</div>
            <div className="flex items-center gap-2 text-slate-600 dark:text-neutral-400">
              <span
                className="w-3 h-3 rounded-full"
                style={{
                  backgroundColor:
                    activeLayer === 'buyers'
                      ? '#3b82f6'
                      : activeLayer === 'sellers'
                      ? '#10b981'
                      : activeLayer === 'inquiries'
                      ? '#8b5cf6'
                      : '#f97316',
                }}
              />
              <span className="capitalize">{activeLayer} Intensity (OSM Circle Radius)</span>
            </div>
          </div>
        </div>

        {/* Hubs Sidebar */}
        <div className="lg:col-span-1 border-t lg:border-t-0 lg:border-l border-slate-200 dark:border-neutral-800 bg-white dark:bg-neutral-900 p-4 max-h-[440px] overflow-y-auto">
          <div className="flex items-center justify-between mb-3">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-neutral-400">
              Major Hubs ({cities.length})
            </span>
            {selectedCity && (
              <button
                onClick={resetView}
                className="text-xs text-orange-600 hover:text-orange-700 font-medium"
              >
                Clear filter
              </button>
            )}
          </div>

          <div className="space-y-2">
            {cities.map((city) => {
              const isSelected = selectedCity === city.city;
              return (
                <button
                  key={city.city}
                  onClick={() => handleCityClick(city)}
                  className={`w-full text-left p-2.5 rounded-lg border transition-all text-xs flex items-center justify-between ${
                    isSelected
                      ? 'border-orange-500 bg-orange-50/80 dark:bg-orange-950/30'
                      : 'border-slate-100 dark:border-neutral-800/80 hover:border-slate-200 dark:hover:border-neutral-700 bg-slate-50/50 dark:bg-neutral-950/40'
                  }`}
                >
                  <div>
                    <div className="font-semibold text-slate-900 dark:text-white flex items-center gap-1.5">
                      <span>{city.city}</span>
                      <span className="text-[10px] text-slate-400 font-normal">({city.country})</span>
                    </div>
                    <div className="text-[11px] text-slate-500 dark:text-neutral-400 mt-0.5">
                      {city.listings_count} listings &bull; {city.shops_count} shops
                    </div>
                  </div>
                  <div className="text-right">
                    <span className="font-semibold text-slate-800 dark:text-neutral-200 block">
                      {activeLayer === 'buyers'
                        ? city.active_buyers_index
                        : activeLayer === 'sellers'
                        ? city.shops_count
                        : activeLayer === 'inquiries'
                        ? city.inquiries_count
                        : city.listings_count}
                    </span>
                    <span className="text-[10px] text-slate-400 uppercase">
                      {activeLayer === 'all' ? 'ads' : activeLayer}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
