import { Capacitor } from '@capacitor/core';
import { Geolocation } from '@capacitor/geolocation';
import api from './api';

export interface GeoCoordinates {
    latitude: number;
    longitude: number;
    accuracy?: number;
}

export interface ReverseGeocodeResult {
    city: string | null;
    region: string | null;
    countryCode: string | null;
    displayName: string | null;
}

export type GeoPermissionState = 'granted' | 'denied' | 'prompt' | 'unavailable' | 'limited';

export interface CurrentLocationResult {
    coords: GeoCoordinates | null;
    permission: GeoPermissionState;
    geocode: ReverseGeocodeResult | null;
    reason?: string;
}

export interface GeoOptions {
    enableHighAccuracy?: boolean;
    timeout?: number;
    maximumAge?: number;
}

const isNative = () => Capacitor.isNativePlatform();

function haversineKm(a: GeoCoordinates, b: GeoCoordinates): number {
    const radius = 6371;
    const dLat = ((b.latitude - a.latitude) * Math.PI) / 180;
    const dLng = ((b.longitude - a.longitude) * Math.PI) / 180;
    const lat1 = (a.latitude * Math.PI) / 180;
    const lat2 = (b.latitude * Math.PI) / 180;
    const h = Math.sin(dLat / 2) ** 2 + Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLng / 2) ** 2;
    return 2 * radius * Math.asin(Math.sqrt(h));
}

function webPermissionState(): Promise<GeoPermissionState> {
    if (!('permissions' in navigator) || !navigator.permissions?.query) {
        return Promise.resolve('prompt');
    }
    return navigator.permissions
        .query({ name: 'geolocation' as PermissionName })
        .then((status) => status.state as GeoPermissionState)
        .catch(() => 'prompt');
}

function getWebPosition(options: GeoOptions): Promise<GeoCoordinates> {
    return new Promise((resolve, reject) => {
        if (!navigator.geolocation) {
            reject(new Error('Geolocation is not available on this device.'));
            return;
        }
        navigator.geolocation.getCurrentPosition(
            ({ coords }) =>
                resolve({
                    latitude: coords.latitude,
                    longitude: coords.longitude,
                    accuracy: coords.accuracy,
                }),
            (error) => reject(error),
            {
                enableHighAccuracy: options.enableHighAccuracy ?? true,
                timeout: options.timeout ?? 10000,
                maximumAge: options.maximumAge ?? 60000,
            },
        );
    });
}

export const locationService = {
    isNative,

    async checkPermission(): Promise<GeoPermissionState> {
        if (!isNative()) return webPermissionState();
        try {
            const status = await Geolocation.checkPermissions();
            return status.location as GeoPermissionState;
        } catch {
            return 'unavailable';
        }
    },

    async requestPermission(): Promise<GeoPermissionState> {
        if (!isNative()) return webPermissionState();
        try {
            const status = await Geolocation.requestPermissions();
            return status.location as GeoPermissionState;
        } catch {
            return 'denied';
        }
    },

    async getCurrentPosition(options: GeoOptions = {}): Promise<GeoCoordinates> {
        if (!isNative()) return getWebPosition(options);
        const position = await Geolocation.getCurrentPosition({
            enableHighAccuracy: options.enableHighAccuracy ?? true,
            timeout: options.timeout ?? 10000,
            maximumAge: options.maximumAge ?? 60000,
        });
        return {
            latitude: position.coords.latitude,
            longitude: position.coords.longitude,
            accuracy: position.coords.accuracy,
        };
    },

    async reverseGeocode(coords: GeoCoordinates): Promise<ReverseGeocodeResult | null> {
        try {
            const controller = new AbortController();
            const timer = setTimeout(() => controller.abort(), 6000);
            const response = await fetch(
                `https://nominatim.openstreetmap.org/reverse?lat=${coords.latitude}&lon=${coords.longitude}&format=json`,
                { headers: { 'Accept-Language': 'en' }, signal: controller.signal },
            );
            clearTimeout(timer);
            if (!response.ok) return null;
            const data = await response.json();
            const address = data.address || {};
            return {
                city: address.city || address.town || address.village || address.county || address.suburb || null,
                region: address.state || address.region || null,
                countryCode: address.country_code ? String(address.country_code).toUpperCase() : null,
                displayName: data.display_name || null,
            };
        } catch {
            return null;
        }
    },

    async getCurrentLocation(options: GeoOptions = {}): Promise<CurrentLocationResult> {
        const permission = await this.requestPermission();
        if (permission === 'denied') {
            return { coords: null, permission, geocode: null, reason: 'Location permission was denied.' };
        }
        if (permission === 'unavailable') {
            return { coords: null, permission, geocode: null, reason: 'Location services are unavailable.' };
        }
        try {
            const coords = await this.getCurrentPosition(options);
            const geocode = await this.reverseGeocode(coords);
            return { coords, permission: 'granted', geocode };
        } catch (error: any) {
            const message = String(error?.message || '').toLowerCase();
            const denied = message.includes('denied') || message.includes('permission');
            return {
                coords: null,
                permission: denied ? 'denied' : permission,
                geocode: null,
                reason: error?.message || 'Unable to determine your location.',
            };
        }
    },

    async getNearbyListings(city: string | null, limit = 20): Promise<any[]> {
        if (!city) return [];
        try {
            const response = await api.get('/listings/', {
                params: { location: city, limit, status: 'active' },
            });
            return Array.isArray(response.data) ? response.data : response.data?.items ?? [];
        } catch {
            return [];
        }
    },

    async getNearbyShops(coords: GeoCoordinates, limit = 20, radiusKm = 50): Promise<any[]> {
        try {
            const response = await api.get('/listings/shops', { params: { limit: 200 } });
            const shops: any[] = response.data?.shops ?? [];
            return shops
                .filter((shop) => typeof shop.location_lat === 'number' && typeof shop.location_lng === 'number')
                .map((shop) => ({
                    ...shop,
                    distance_km: haversineKm(coords, {
                        latitude: shop.location_lat,
                        longitude: shop.location_lng,
                    }),
                }))
                .filter((shop) => shop.distance_km <= radiusKm)
                .sort((a, b) => a.distance_km - b.distance_km)
                .slice(0, limit);
        } catch {
            return [];
        }
    },

    haversineKm,
};

export default locationService;
