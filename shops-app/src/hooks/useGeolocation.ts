import { useCallback, useState } from 'react';
import {
    locationService,
    type CurrentLocationResult,
    type GeoCoordinates,
} from '@/services/location';
import { useLocationStore } from '@/store/useLocation';

export interface UseGeolocationState {
    loading: boolean;
    error: string | null;
    coords: GeoCoordinates | null;
    result: CurrentLocationResult | null;
}

export function useGeolocation() {
    const setLocation = useLocationStore((s) => s.setLocation);
    const setPermissionAsked = useLocationStore((s) => s.setPermissionAsked);

    const [state, setState] = useState<UseGeolocationState>({
        loading: false,
        error: null,
        coords: null,
        result: null,
    });

    const detect = useCallback(
        async (options?: { enableHighAccuracy?: boolean; timeout?: number }) => {
            setState((s) => ({ ...s, loading: true, error: null }));
            setPermissionAsked(true);
            try {
                const result = await locationService.getCurrentLocation(options);
                if (result.coords) {
                    const city =
                        result.geocode?.city ||
                        result.geocode?.region ||
                        result.geocode?.displayName ||
                        null;
                    setLocation(
                        city,
                        result.coords.latitude,
                        result.coords.longitude,
                        result.geocode?.countryCode,
                    );
                }
                setState({
                    loading: false,
                    error: result.coords ? null : result.reason ?? 'Unable to determine your location.',
                    coords: result.coords,
                    result,
                });
                return result;
            } catch (error: any) {
                const message = error?.message || 'Unable to determine your location.';
                setState({ loading: false, error: message, coords: null, result: null });
                return null;
            }
        },
        [setLocation, setPermissionAsked],
    );

    return { ...state, detect };
}

export default useGeolocation;
