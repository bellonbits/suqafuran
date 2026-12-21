import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { authService } from '@/services/auth';
import { useAuthStore } from '@/store/useAuth';
import { identifyUser, trackEvent, trackLogin, trackSignUp, trackAuthFunnel } from '@/lib/analytics';

export default function AuthCallbackPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { login: storeLogin } = useAuthStore();
  const [error, setError] = useState('');

  useEffect(() => {
    const token = searchParams.get('token');
    const provider = searchParams.get('provider') || 'google';
    const isNew = searchParams.get('is_new') === '1';

    if (!token) {
      setError('Authentication failed. No access token was received.');
      trackAuthFunnel('signup_error', { method: provider, stage: 'oauth_callback', error_code: 'missing_token' });
      return;
    }

    let cancelled = false;
    (async () => {
      try {
        const me = await authService.getMe(token);
        if (cancelled) return;
        storeLogin(me, token);
        identifyUser(me);

        const role = (me as any).role;
        if (isNew) {
          trackEvent('Signup Completed', { method: provider });
          trackSignUp({ method: provider, user_role: role });
        } else {
          trackEvent('Login', { method: provider });
          trackLogin({ method: provider, user_role: role });
        }

        const rawReturnTo =
          localStorage.getItem('suqafuran_auth_return_to') ||
          sessionStorage.getItem('suqafuran_auth_return_to') ||
          '/';
        localStorage.removeItem('suqafuran_auth_return_to');
        sessionStorage.removeItem('suqafuran_auth_return_to');
        const isAuthOrRoot =
          !rawReturnTo ||
          rawReturnTo === '/' ||
          rawReturnTo === '/login' ||
          rawReturnTo === '/signup' ||
          rawReturnTo.startsWith('/auth/callback');
        const returnTo = isNew && isAuthOrRoot ? '/account' : isAuthOrRoot ? '/' : rawReturnTo;
        navigate(returnTo, { replace: true });
      } catch {
        if (cancelled) return;
        setError('Could not complete sign-in. Please try again.');
        trackAuthFunnel('signup_error', { method: provider, stage: 'oauth_get_me', error_code: 'get_me_failed' });
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [searchParams, navigate, storeLogin]);

  if (error) {
    return (
      <div className="min-h-[60vh] flex flex-col items-center justify-center px-4 text-center">
        <p className="text-sm font-bold text-red-600 dark:text-red-400 mb-4">{error}</p>
        <button
          onClick={() => navigate('/signup', { replace: true })}
          className="px-5 py-2.5 rounded-xl bg-neutral-900 dark:bg-white text-white dark:text-black text-xs font-bold"
        >
          Back to Sign Up
        </button>
      </div>
    );
  }

  return (
    <div className="min-h-[60vh] flex flex-col items-center justify-center gap-3 px-4">
      <Loader2 className="w-7 h-7 animate-spin text-orange-500" />
      <p className="text-sm font-semibold text-gray-600 dark:text-neutral-300">
        Completing your sign in...
      </p>
    </div>
  );
}
