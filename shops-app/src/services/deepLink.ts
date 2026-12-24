export const DEEP_LINK_HOSTS = ['app.suqafuran.com', 'suqafuran.com', 'www.suqafuran.com'];
export const DEEP_LINK_SCHEMES = ['com.suqafuran.app', 'suqafuran'];

const SINGLE_SEGMENT_ROUTES = new Set([
    '',
    'shops',
    'shop',
    'search',
    'cart',
    'checkout',
    'help-center',
    'support',
    'safe-trading-tips',
    'terms-of-use',
    'return-policy',
    'returns',
    'refund-policy',
    'login',
    'signup',
    'reset-password',
    'account',
    'messages',
    'orders',
    'favorites',
    'saved-searches',
    'price-alerts',
    'following',
    'post-ad',
    'sell',
    'ai-shopper',
    'ai',
    'settings',
]);

const TWO_SEGMENT_BASES = new Set([
    'listing',
    'shop',
    'seller',
    'messages',
    'orders',
    'search',
    'category',
    'shops',
    'account',
    'auth',
    'settings',
    'seller-dashboard',
]);

function withQuery(pathname: string, search: string, hash: string): string {
    return `${pathname}${search || ''}${hash || ''}`;
}

function normalizePath(rawPathname: string): string | null {
    let path = rawPathname.replace(/\/+/g, '/').replace(/\/+$/, '');
    if (!path) return '/';
    if (!path.startsWith('/')) path = `/${path}`;

    const segments = path.split('/').filter(Boolean);
    const first = segments[0] ?? '';
    const second = segments[1];

    // Never treat backend API, static asset, or well-known URLs as in-app category routes
    if (first === 'api' || first === 'assets' || first === '.well-known') {
        return null;
    }

    // Listing / product detail aliases used by web share links, backend
    // emails and push payloads all resolve to the app's /listing/:id route.
    if (first === 'product' || first === 'ad' || first === 'listing' || first === 'listings') {
        return second ? `/listing/${second}` : '/';
    }
    if (first === 'seller' || first === 'sellers' || first === 'user') {
        return second ? `/shop/${second}` : '/shops';
    }
    if (first === 'signin') return '/login';
    if (first === 'register') return '/signup';
    if (first === 'reset' || first === 'forgot-password' || first === 'password-reset') return '/reset-password';
    if ((first === 'account' || first === 'auth') && (second === 'reset' || second === 'reset-password')) {
        return '/reset-password';
    }
    if ((first === 'category' || first === 'categories') && second) return `/${second}`;

    if (SINGLE_SEGMENT_ROUTES.has(first)) {
        return path;
    }

    if (TWO_SEGMENT_BASES.has(first)) {
        return path;
    }

    // Everything else is treated as a category slug (`/:category`), which is
    // the catch-all route in the storefront router.
    return `/${first}`;
}

export function parseDeepLink(rawUrl: string): string | null {
    if (!rawUrl) return null;

    let url: URL;
    try {
        url = new URL(rawUrl);
    } catch {
        if (rawUrl.startsWith('/')) {
            const [pathPart, ...rest] = rawUrl.split('?');
            const normalized = normalizePath(pathPart);
            if (!normalized) return null;
            const query = rest.length ? `?${rest.join('?')}` : '';
            return withQuery(normalized, query, '');
        }
        return null;
    }

    const scheme = url.protocol.replace(':', '').toLowerCase();

    if (DEEP_LINK_SCHEMES.includes(scheme)) {
        const combined = `/${url.hostname}${url.pathname}`;
        const normalized = normalizePath(combined || '/');
        return normalized ? withQuery(normalized, url.search, url.hash) : null;
    }

    if (!DEEP_LINK_HOSTS.includes(url.hostname.toLowerCase())) {
        return null;
    }

    // Support links that still carry the legacy `/app` prefix.
    const pathname = url.pathname.replace(/^\/app(?=\/)/, '');
    const normalized = normalizePath(pathname || '/');
    return normalized ? withQuery(normalized, url.search, url.hash) : null;
}

export function isDeepLink(url: string): boolean {
    return parseDeepLink(url) !== null;
}

export const deepLinkService = {
    parseDeepLink,
    isDeepLink,
    DEEP_LINK_HOSTS,
    DEEP_LINK_SCHEMES,
};

export default deepLinkService;
