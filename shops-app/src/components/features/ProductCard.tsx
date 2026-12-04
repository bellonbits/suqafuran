"use client";

import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { Heart, ShieldCheck, Star, Plus, ShoppingCart, Check } from 'lucide-react';
import { useFavoritesStore } from '../../store/useFavorites';
import { useAuthStore } from '../../store/useAuth';
import { useAuthModal } from '../../store/useAuthModal';
import { useCurrencyStore } from '../../store/useCurrency';
import { useCart } from '../../store/useCart';
import { trackEvent, trackSaveItem, trackSelectItem, trackAddToCart } from '@/lib/analytics';
import { formatConvertedPrice } from '../../lib/currency';
import { useLocalizedField } from '../../lib/i18n';
import { FeaturedBadge } from '../ads/FeaturedBadge';
import { advertisingService } from '@/services/advertising';
import { optimizeCloudinaryUrl } from '@/services/api';
import type { Listing } from '../../types';

interface ProductCardProps {
    listing: Listing;
    /** Show the seller/shop this item comes from (e.g. for "Direct from verified local sellers" sections) */
    showSeller?: boolean;
    /** Optional deal badge -- e.g. a "Today's Deals" carousel showing a discount + struck-through original price. Omit for the normal (no discount) card. */
    discountPercent?: number;
    originalPrice?: number;
    /** Category label shown under the title, e.g. "Fashion" */
    categoryName?: string;
    /** 'vertical' (default) is the grid/carousel card: image on top. 'horizontal' is a list-row: fixed-size image on the left, details (including description) on the right. */
    layout?: 'vertical' | 'horizontal';
    /** Whether this image is an LCP/above-the-fold image */
    priority?: boolean;
}

export const ProductCard: React.FC<ProductCardProps> = ({ listing, showSeller, discountPercent, originalPrice, categoryName, layout = 'vertical', priority = false }) => {
    const [isFeatured, setIsFeatured] = useState(false);
    const [justAddedToCart, setJustAddedToCart] = useState(false);
    const addItem = useCart((s) => s.addItem);
    const inCart = useCart((s) => s.items.some((i) => i.id === String(listing.id)));

    const { isAuthenticated } = useAuthStore();
    const openAuthModal = useAuthModal((s) => s.open);
    const isFavorite = useFavoritesStore((s) => s.isFavorite(listing.id));
    const toggleFavorite = useFavoritesStore((s) => s.toggleFavorite);
    const displayCurrency = useCurrencyStore((s) => s.currency);
    const field = useLocalizedField();

    const title = field(listing.title_en, listing.title_so) || listing.title_en;

    const handleAddToCart = (e: React.MouseEvent) => {
        e.preventDefault();
        e.stopPropagation();

        addItem({
            id: String(listing.id),
            title: title || listing.title_en || 'Product',
            price: Number(listing.price || 0),
            image: displayImage,
            quantity: 1,
            owner_id: listing.owner_id || listing.owner?.id,
            seller_id: String(listing.owner_id || listing.owner?.id || ''),
            owner: listing.owner ? {
                full_name: listing.owner.full_name,
                phone: listing.owner.phone,
                email: listing.owner.email,
                avatar_url: listing.owner.avatar_url,
            } : undefined
        });

        trackEvent('Add to Cart', {
            listing_id: listing.id,
            title: title || listing.title_en,
            price: listing.price,
            currency: listing.currency || 'KES',
            owner_id: listing.owner_id || listing.owner?.id,
            source: 'feature_product_card',
        });
        trackAddToCart({
            id: listing.id,
            name: title || listing.title_en || 'Product',
            category: listing.category_id ? String(listing.category_id) : 'General',
            price: Number(listing.price || 0),
            quantity: 1,
            currency: listing.currency || 'KES',
            seller_id: listing.owner_id || listing.owner?.id,
        });

        setJustAddedToCart(true);
        setTimeout(() => setJustAddedToCart(false), 1500);
    };

    // Check if listing is featured
    useEffect(() => {
        const checkFeatured = async () => {
            const featured = await advertisingService.isListingFeatured(listing.id);
            setIsFeatured(featured);
            // Track impression
            if (featured) {
                await advertisingService.trackListingImpression(listing.id);
            }
        };
        checkFeatured();
    }, [listing.id]);

    const handleToggleFavorite = (e: React.MouseEvent) => {
        e.preventDefault();
        e.stopPropagation();
        if (!isAuthenticated) {
            openAuthModal('signin');
            return;
        }
        trackSaveItem({
            item_id: listing.id,
            item_name: title || listing.title_en || 'Product',
            item_category: categoryName || 'General',
            price: Number(listing.price || 0),
            action: isFavorite ? 'unsave' : 'save',
        });
        toggleFavorite(listing.id);
    };

    // Generate fallback visuals if listing images are missing
    const rawImage = (listing.images && listing.images.length > 0)
        ? listing.images[0]
        : 'https://images.unsplash.com/photo-1542291026-7eec264c27ff?q=80&w=600&auto=format&fit=crop'; // fallback sneaker image
    const displayImage = optimizeCloudinaryUrl(rawImage, { width: 500, quality: 'auto', fetch_format: 'auto' }) || rawImage;

    const cornerBadges = (
        <>
            {!!discountPercent && (
                <div className="absolute top-2 left-2 z-10 rounded bg-[#e81f44] px-2 py-1 text-[10px] font-extrabold text-white">
                    -{discountPercent}%
                </div>
            )}

            {isFeatured && (
                <div className={`absolute top-2 left-2 z-10 ${discountPercent ? 'mt-7' : ''}`}>
                    <FeaturedBadge size="sm" />
                </div>
            )}

            {listing.condition && listing.condition !== 'New' && (
                <span className={`absolute left-2 top-2 rounded-full bg-slate-900/75 backdrop-blur-md px-2.5 py-1 text-[9px] font-black text-white uppercase tracking-wider ${isFeatured ? 'mt-6' : ''} ${discountPercent && !isFeatured ? 'mt-7' : ''}`}>
                    {listing.condition}
                </span>
            )}
        </>
    );

    const sellerInfo = showSeller && listing.owner && (
        <div className="space-y-1">
            <div className="flex items-center gap-1 text-[11px] text-gray-700 dark:text-neutral-200 font-bold truncate">
                <span className="truncate">{listing.owner.full_name}</span>
                {listing.owner.is_verified && <ShieldCheck className="h-3 w-3 text-orange-600 dark:text-orange-400 shrink-0" />}
            </div>
            {listing.owner.rating && (
                <div className="flex items-center gap-1 text-[10px] text-gray-600 dark:text-neutral-300">
                    <div className="flex items-center gap-0.5">
                        <Star className="h-2.5 w-2.5 fill-amber-400 text-amber-400" />
                        <span className="font-bold">{listing.owner.rating.toFixed(1)}</span>
                    </div>
                    {listing.owner.reviews_count && (
                        <span className="text-gray-500 dark:text-neutral-400">({listing.owner.reviews_count} reviews)</span>
                    )}
                </div>
            )}
            {listing.owner.response_time && (
                <div className="text-[9px] text-gray-500 dark:text-neutral-400 font-medium">
                    Replies {listing.owner.response_time}
                </div>
            )}
        </div>
    );

    const priceBlock = (
        <div className="flex items-baseline gap-1.5">
            <div className="text-base font-black text-gray-900 dark:text-neutral-50">
                {formatConvertedPrice(listing?.price ?? 0, listing.currency, displayCurrency)}
            </div>
            {!!originalPrice && originalPrice > (listing?.price ?? 0) && (
                <div className="text-xs font-semibold text-gray-400 dark:text-neutral-400 line-through">
                    {formatConvertedPrice(originalPrice, listing.currency, displayCurrency)}
                </div>
            )}
        </div>
    );

    if (layout === 'horizontal') {
        return (
            <Link
                to={`/listing/${listing.id}`}
                state={{ listing }}
                onClick={() => trackSelectItem({
                    id: listing.id,
                    name: title || listing.title_en || 'Product',
                    category: categoryName || 'General',
                    price: Number(listing.price || 0),
                    seller_id: listing.owner_id,
                })}
                className="flex gap-3 sm:gap-4 w-full text-left hover:no-underline group"
            >
                <div className="relative w-24 h-24 sm:w-32 sm:h-32 shrink-0 rounded-lg overflow-hidden bg-slate-50 dark:bg-neutral-950 border border-gray-100 dark:border-neutral-800/80 cursor-pointer">
                    <img
                        src={displayImage}
                        alt={listing.title_en}
                        className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
                        loading={priority ? 'eager' : 'lazy'}
                        decoding="async"
                        {...(priority ? ({ fetchpriority: 'high' } as any) : {})}
                    />
                    {cornerBadges}
                </div>

                <div className="flex-1 min-w-0 flex flex-col justify-between py-0.5">
                    <div className="space-y-1">
                        <h3 className="line-clamp-2 text-sm font-semibold text-gray-900 dark:text-neutral-50 leading-snug">
                            {field(listing.title_en, listing.title_so)}
                        </h3>

                        {categoryName && (
                            <div className="text-xs text-gray-500 dark:text-neutral-300">
                                {categoryName}
                            </div>
                        )}

                        {listing.description_en && (
                            <p className="line-clamp-2 text-xs text-gray-500 dark:text-neutral-300">
                                {listing.description_en}
                            </p>
                        )}

                        {sellerInfo}
                    </div>

                    <div className="flex items-end justify-between gap-4 mt-2">
                        {priceBlock}

                        <div className="flex items-center gap-1.5 shrink-0">
                            <button
                                type="button"
                                onClick={handleAddToCart}
                                aria-label={justAddedToCart || inCart ? "In cart" : "Add to cart"}
                                className={`h-10 w-10 rounded-full flex items-center justify-center active:scale-95 transition-all cursor-pointer shadow-sm ${
                                    justAddedToCart || inCart
                                        ? 'bg-emerald-600 text-white'
                                        : 'bg-white border border-gray-200 text-gray-700 hover:bg-orange-500 hover:text-white dark:bg-neutral-900 dark:border-neutral-800 dark:text-neutral-200 dark:hover:bg-orange-500'
                                }`}
                            >
                                {justAddedToCart || inCart ? (
                                    <Check className="h-4 w-4" />
                                ) : (
                                    <ShoppingCart className="h-4 w-4" />
                                )}
                            </button>
                            <button
                                onClick={handleToggleFavorite}
                                aria-label={isFavorite ? 'Remove from favorites' : 'Add to favorites'}
                                className="h-10 w-10 rounded-full bg-white border border-gray-200 shadow-sm flex items-center justify-center hover:bg-gray-50 active:scale-95 transition-all dark:bg-neutral-900 dark:border-neutral-800 cursor-pointer"
                            >
                                <Heart className={`h-4 w-4 ${isFavorite ? 'fill-red-500 text-red-500' : 'text-gray-700 dark:text-neutral-100'}`} />
                            </button>
                        </div>
                    </div>
                </div>
            </Link>
        );
    }

    return (
        <Link
            to={`/listing/${listing.id}`}
            state={{ listing }}
            onClick={() => trackSelectItem({
                id: listing.id,
                name: title || listing.title_en || 'Product',
                category: categoryName || 'General',
                price: Number(listing.price || 0),
                seller_id: listing.owner_id,
            })}
            className="block group w-full text-left hover:no-underline"
        >
            <div
                className="relative aspect-square rounded-lg overflow-hidden bg-slate-50 dark:bg-neutral-950 border border-gray-100 dark:border-neutral-800/80 cursor-pointer"
                style={{ contain: 'layout paint', transform: 'translateZ(0)' }}
            >
                <img
                    src={displayImage}
                    alt={listing.title_en}
                    width={400}
                    height={400}
                    className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
                    loading={priority ? 'eager' : 'lazy'}
                    decoding="async"
                    {...(priority ? ({ fetchpriority: 'high' } as any) : {})}
                />

                {cornerBadges}

                {/* Cart Button (bottom-right of image) */}
                <button
                    type="button"
                    onClick={handleAddToCart}
                    aria-label={justAddedToCart || inCart ? "In cart" : "Add to cart"}
                    className={`absolute bottom-2 right-2 h-10 w-10 sm:h-11 sm:w-11 rounded-full shadow-md flex items-center justify-center active:scale-95 transition-all cursor-pointer z-10 backdrop-blur-sm ${
                        justAddedToCart || inCart
                            ? 'bg-emerald-600 text-white ring-2 ring-white dark:ring-neutral-900'
                            : 'bg-white/95 border border-gray-200/80 text-gray-800 hover:bg-orange-500 hover:text-white dark:bg-neutral-900/95 dark:border-neutral-700/80 dark:text-neutral-100 dark:hover:bg-orange-500'
                    }`}
                >
                    {justAddedToCart || inCart ? (
                        <Check className="h-4 w-4" />
                    ) : (
                        <ShoppingCart className="h-4 w-4" />
                    )}
                </button>

                <button
                    onClick={handleToggleFavorite}
                    aria-label={isFavorite ? `Remove ${title} from favorites` : `Add ${title} to favorites`}
                    className="absolute top-2 right-2 h-10 w-10 sm:h-11 sm:w-11 rounded-full bg-white/90 border border-gray-200 shadow-md flex items-center justify-center hover:bg-white active:scale-95 transition-all dark:bg-neutral-900/90 dark:border-neutral-800 cursor-pointer z-10"
                >
                    <Heart className={`h-4 w-4 ${isFavorite ? 'fill-red-500 text-red-500' : 'text-gray-700 dark:text-neutral-100'}`} />
                </button>
            </div>

            <div className="pt-2.5 space-y-1">
                <h3 className="line-clamp-2 text-sm font-semibold text-gray-900 dark:text-neutral-50 leading-snug">
                    {field(listing.title_en, listing.title_so)}
                </h3>

                {categoryName && (
                    <div className="text-xs text-gray-500 dark:text-neutral-300">
                        {categoryName}
                    </div>
                )}

                {priceBlock}

                {sellerInfo}
            </div>
        </Link>
    );
};
