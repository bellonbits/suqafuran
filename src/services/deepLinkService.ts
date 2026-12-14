export const DEEP_LINK_HOSTS = ['app.suqafuran.com', 'suqafuran.com', 'www.suqafuran.com'];
export const DEEP_LINK_SCHEMES = ['com.suqafuran.app', 'suqafuran'];

const PUBLIC_PATHS = new Set([
    '/',
    '/login',
    '/signup',
    '/forgot-password',
    '/reset-password',
    '/messages',
    '/notifications',
    '/favorites',
    '/dashboard',
    '/my-ads',
    '/settings',
    '/shops',
    '/search',
    '/about',
    '/contact',
    '/download',
    '/safety',
    '/privacy',
    '/terms',
    '/delete-account',
    '/discovery',
    '/discover',
    '/business',
    '/seller-dashboard',
    '/premium',
    '/followers',
    '/feedback',
    '/performance',
    '/help',
    '/kh',
]);

function withQuery(pathname: string, search: string, hash: string): string {
    return `${pathname}${search || ''}${hash || ''}`;
}

function normalizePath(pathname: string): string {
    let path = pathname.replace(/\/+$/, '');
    if (!path) return '/';
    if (!path.startsWith('/')) path = `/${path}`;

    const segments = path.split('/').filter(Boolean);

    const first = segments[0];
    const second = segments[1];

    if (first === 'product' || first === 'ad' || first === 'listing' || first === 'listings') {
        if (!second) return '/';
        return `/listing/${second}`;
    }
    if (first === 'user' && second) {
        return `/seller/${second}`;
    }
    if (first === 'shop' && second) {
        return `/shop/${second}`;
    }
    if (first === 'category' && second) {
        return `/category/${second}`;
    }
    if (first === 'register') {
        return '/signup';
    }
    if (first === 'account' && second === 'reset') {
        return '/reset-password';
    }
    if (first === 'reset' && second) {
        return '/reset-password';
    }

    if (PUBLIC_PATHS.has(path)) {
        return path;
    }

    if (segments.length >= 2) {
        const base = `/${segments.slice(0, 2).join('/')}`;
        if (PUBLIC_PATHS.has(base)) {
            return path;
        }
        if (base === '/admin-dashboard' || base === '/seller-dashboard' || base === '/agent-dashboard') {
            return path;
        }
    }

    return path;
}

export function parseDeepLink(rawUrl: string): string | null {
    if (!rawUrl) return null;
    let url: URL;
    try {
        url = new URL(rawUrl);
    } catch {
        if (rawUrl.startsWith('/')) {
            const [pathPart, ...rest] = rawUrl.split('?');
            const query = rest.length ? `?${rest.join('?')}` : '';
            return withQuery(normalizePath(pathPart), query, '');
        }
        return null;
    }

    const scheme = url.protocol.replace(':', '').toLowerCase();

    if (DEEP_LINK_SCHEMES.includes(scheme)) {
        const combined = `/${url.host}${url.pathname}`.replace(/\/{2,}/g, '/');
        return withQuery(normalizePath(combined || '/'), url.search, url.hash);
    }

    if (!DEEP_LINK_HOSTS.includes(url.hostname.toLowerCase())) {
        return null;
    }

    const pathname = url.pathname.replace(/^\/app(?=\/)/, '');
    return withQuery(normalizePath(pathname || '/'), url.search, url.hash);
}

export function isDeepLink(url: string): boolean {
    return parseDeepLink(url) !== null;
}

export default { parseDeepLink, isDeepLink, DEEP_LINK_HOSTS, DEEP_LINK_SCHEMES };
