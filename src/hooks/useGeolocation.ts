import { useCallback, useState } from 'react';
import { locationService } from '../services/locationService';
import type { CurrentLocationResult, GeoOptions } from '../services/locationService';
import { useLocationStore } from '../store/useLocationStore';

export interface GeolocationState {
    loading: boolean;
    error: string | null;
    result: CurrentLocationResult | null;
    nearby: any[];
    loadingNearby: boolean;
}

export function useGeolocation() {
    const setLocation = useLocationStore((s) => s.setLocation);
    const setCountryCode = useLocationStore((s) => s.setCountryCode);

    const [state, setState] = useState<GeolocationState>({
        loading: false,
        error: null,
        result: null,
        nearby: [],
        loadingNearby: false,
    });

    const request = useCallback(
        async (options?: GeoOptions): Promise<CurrentLocationResult> => {
            setState((prev) => ({ ...prev, loading: true, error: null }));
            const result = await locationService.getCurrentLocation(options);

            if (result.coords) {
                setLocation(
                    result.geocode?.city ?? null,
                    result.coords.latitude,
                    result.coords.longitude,
                );
                if (result.geocode?.countryCode) {
                    setCountryCode(result.geocode.countryCode);
                }
            }

            setState((prev) => ({
                ...prev,
                loading: false,
                result,
                error: result.coords ? null : result.reason ?? 'Unable to determine your location.',
            }));
            return result;
        },
        [setLocation, setCountryCode],
    );

    const findNearby = useCallback(
        async (limit = 20): Promise<any[]> => {
            const city =
                state.result?.geocode?.city ??
                useLocationStore.getState().city ??
                null;
            setState((prev) => ({ ...prev, loadingNearby: true }));
            const nearby = await locationService.getNearbyListings(city, limit);
            setState((prev) => ({ ...prev, loadingNearby: false, nearby }));
            return nearby;
        },
        [state.result],
    );

    const clear = useCallback(() => {
        setState({ loading: false, error: null, result: null, nearby: [], loadingNearby: false });
    }, []);

    return {
        ...state,
        request,
        findNearby,
        clear,
        isSupported: locationService.isNative() || 'geolocation' in navigator,
    };
}

export default useGeolocation;
