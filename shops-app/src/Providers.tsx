import React, { useState, useEffect } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useAuthStore } from './store/useAuth';
import { useFavoritesStore } from './store/useFavorites';
import { useLocationStore } from './store/useLocation';
import { locationService } from './services/location';
import { identifyUser, captureAcquisitionChannel } from './lib/analytics';
import { RealtimeConnection } from './components/shared/RealtimeConnection';
import { NotificationToast } from './components/shared/NotificationToast';
import { OfflineBanner } from './components/OfflineBanner';
import { BottomNav } from './components/shared/BottomNav';
import { pushNotificationsService } from './services/push-notifications';

export default function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(() => new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 5 * 60 * 1000,
        gcTime: 30 * 60 * 1000,
        refetchOnWindowFocus: false,
        retry: false
      }
    }
  }));

  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const isHydrated = useAuthStore((s) => s.isHydrated);
  const locationHydrated = useLocationStore((s) => s.isHydrated);
  const locationCity = useLocationStore((s) => s.city);
  const locationLat = useLocationStore((s) => s.lat);
  const locationPermissionAsked = useLocationStore((s) => s.permissionAsked);
  const setLocation = useLocationStore((s) => s.setLocation);
  const setLocationPermissionAsked = useLocationStore((s) => s.setPermissionAsked);

  // First-touch channel needs to be captured unconditionally, before
  // anyone has signed up, so it's already attached as a super property by
  // the time Signup Completed/Purchase eventually fire.
  useEffect(() => {
    captureAcquisitionChannel();
  }, []);

  useEffect(() => {
    if (isHydrated && isAuthenticated) {
      useFavoritesStore.getState().hydrate();
      // Re-identify on every app load with a persisted session, not just
      // at the login/signup moment -- otherwise a returning visitor's
      // later sessions are invisible to Mixpanel's identity graph, and
      // retention/LTV/cohort reports never see the same person twice.
      const user = useAuthStore.getState().user;
      if (user) identifyUser(user);
      pushNotificationsService.registerDeviceToken();
    }
  }, [isHydrated, isAuthenticated]);

  // Auto-detect location once on first app open if no location is saved yet.
  // Uses Capacitor Geolocation on native iOS/Android so the OS prompt shows
  // "Suqafuran" instead of the WebView scheme ("://").
  useEffect(() => {
    if (!locationHydrated || locationPermissionAsked || locationCity || locationLat !== null) {
      return;
    }
    setLocationPermissionAsked(true);
    let active = true;
    locationService
      .getCurrentLocation({ enableHighAccuracy: false, timeout: 10000 })
      .then((result) => {
        if (!active || !result.coords) return;
        const detectedCity =
          result.geocode?.city ||
          result.geocode?.region ||
          result.geocode?.displayName ||
          null;
        setLocation(
          detectedCity,
          result.coords.latitude,
          result.coords.longitude,
          result.geocode?.countryCode,
        );
      })
      .catch(() => {
        // Silent graceful fallback if user denies or GPS is unavailable
      });
    return () => {
      active = false;
    };
  }, [locationHydrated, locationPermissionAsked, locationCity, locationLat, setLocation, setLocationPermissionAsked]);

  return (
    <QueryClientProvider client={queryClient}>
      <RealtimeConnection />
      <NotificationToast />
      <OfflineBanner />
      <div className="min-h-screen flex flex-col">
        {children}
      </div>
      <BottomNav />
    </QueryClientProvider>
  );
}
