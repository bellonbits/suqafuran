"use client";

import React, { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useParams, useLocation } from 'react-router-dom';
import { useRouter } from 'next/navigation';
import {
    MapPin, ShieldCheck, Heart, Share2, MessageSquare, ArrowLeft, Eye, Star, X,
    AlertTriangle, Store, CheckCircle2, Check, Tag, ShoppingCart,
} from 'lucide-react';
import api, { optimizeCloudinaryUrl } from '@/services/api';
import { listingsService, makeShopSlug } from '@/services/listings';
import { feedbackService, averageRating } from '@/services/feedback';
import { analyticsService } from '@/services/analytics';
import { attributionService } from '@/services/attributionService';
import { offersService } from '@/services/offers';
import { nativeFileService } from '@/services/nativeFiles';
import { useTrackItemView } from '@/hooks/useViewTracking';
import { useFavoritesStore } from '@/store/useFavorites';
import { useCart } from '@/store/useCart';
import { useAuthStore } from '@/store/useAuth';
import { useAuthModal } from '@/store/useAuthModal';
import { useCurrencyStore } from '@/store/useCurrency';
import { formatConvertedPrice } from '@/lib/currency';
import { useLocalizedField } from '@/lib/i18n';
import { ProductCard } from '@/components/features/ProductCard';
import { trackEvent, trackViewItem, trackAddToCart, trackStartChat, trackContactSeller, trackShare } from '@/lib/analytics';
import type { Listing, Feedback } from '@/types';

type DetailTab = 'description' | 'specs' | 'seller';

const FALLBACK_IMAGE = 'https://images.unsplash.com/photo-1542291026-7eec264c27ff?q=80&w=600&auto=format&fit=crop';

export default function ProductDetailPage() {
    const router = useRouter();
    const { id = '' } = useParams<{ id: string }>();
    const location = useLocation();

    // Preload listing from router state, individual cache, or global listings cache
    // so clicking a product renders IMMEDIATELY (0ms, no lag, no skeleton).
    const getPreload = (): Listing | null => {
        const preloaded = (location.state as { listing?: Listing } | null)?.listing;
        if (preloaded && String(preloaded.id) === String(id)) return preloaded;

        if (typeof window !== 'undefined') {
            try {
                // 1. Direct listing cache
                const direct = localStorage.getItem(`listing:${id}`);
                if (direct) {
                    const parsed = JSON.parse(direct);
                    if (parsed.value) return parsed.value;
                }
                // 2. Scan all listings cache keys
                for (let i = 0; i < localStorage.length; i++) {
                    const key = localStorage.key(i);
                    if (key && key.startsWith('listings:')) {
                        const raw = localStorage.getItem(key);
                        if (raw) {
                            const data = JSON.parse(raw);
                            if (Array.isArray(data.value)) {
                                const match = data.value.find((l: any) => String(l.id) === String(id));
                                if (match) return match;
                            }
                        }
                    }
                }
            } catch (e) {}
        }
        return null;
    };

    const [listing, setListing] = useState<Listing | null>(() => getPreload());
    const [relatedListings, setRelatedListings] = useState<Listing[]>([]);
    const [categoryName, setCategoryName] = useState('');
    const [activeImage, setActiveImage] = useState(() => getPreload()?.images?.[0] || '');
    const [isLoading, setIsLoading] = useState(() => !getPreload());
    const [loadError, setLoadError] = useState(false);

    const [feedback, setFeedback] = useState<Feedback[]>([]);
    const [reviewRating, setReviewRating] = useState(5);
    const [reviewComment, setReviewComment] = useState('');
    const [submittingReview, setSubmittingReview] = useState(false);
    const [reviewError, setReviewError] = useState('');
    const [showReportModal, setShowReportModal] = useState(false);
    const [reportReason, setReportReason] = useState('');
    const [reportDescription, setReportDescription] = useState('');

    const [activeTab, setActiveTab] = useState<DetailTab>('description');
    const [linkCopied, setLinkCopied] = useState(false);

    // Make offer state
    const [showOfferModal, setShowOfferModal] = useState(false);
    const [offerAmount, setOfferAmount] = useState('');
    const [offerMessage, setOfferMessage] = useState('');
    const [submittingOffer, setSubmittingOffer] = useState(false);
    const [offerSuccess, setOfferSuccess] = useState(false);
    const [offerError, setOfferError] = useState('');

    const { isAuthenticated } = useAuthStore();
    const openAuthModal = useAuthModal((s) => s.open);
    const addItemToCart = useCart((s) => s.addItem);
    const [addedToCart, setAddedToCart] = useState(false);

    const handleAddToCart = () => {
        if (!listing) return;
        addItemToCart({
            id: String(listing.id),
            title: field(listing.title_en, listing.title_so) || listing.title_en || 'Product',
            price: listing.price ?? 0,
            image: listing.images?.[0] || FALLBACK_IMAGE,
            quantity: 1,
            owner_id: listing.owner_id,
            owner: listing.owner ? {
                full_name: listing.owner.full_name || 'Seller',
                phone: (listing.owner as any).phone || '',
                avatar_url: (listing.owner as any).avatar_url,
            } : undefined,
        });
        setAddedToCart(true);
        trackEvent('Added to Cart', { listing_id: listing.id, price: listing.price });
        trackAddToCart({
            id: listing.id,
            name: field(listing.title_en, listing.title_so) || listing.title_en || 'Product',
            category: categoryName || String(listing.category_id || 'General'),
            price: listing.price ?? 0,
            quantity: 1,
            currency: listing.currency || 'KES',
            seller_id: listing.owner_id,
        });
        setTimeout(() => setAddedToCart(false), 2500);
    };

    const isFavorite = useFavoritesStore((s) => listing ? s.isFavorite(listing.id) : false);
    const toggleFavorite = useFavoritesStore((s) => s.toggleFavorite);
    const displayCurrency = useCurrencyStore((s) => s.currency);
    const field = useLocalizedField();

    useTrackItemView(listing?.id || 0);

    useEffect(() => {
        if (!listing) return;
        trackEvent('Product Viewed', {
            listing_id: listing.id,
            category_id: listing.category_id,
            price: listing.price,
            seller_id: listing.owner_id,
        });
        trackViewItem({
            id: listing.id,
            name: field(listing.title_en, listing.title_so) || listing.title_en,
            category: categoryName || String(listing.category_id),
            price: listing.price ?? 0,
            seller_id: listing.owner_id,
            currency: listing.currency || 'KES',
        });
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [listing?.id]);

    useEffect(() => {
        setLoadError(false);
        setFeedback([]);
        setRelatedListings([]);
        setCategoryName('');

        const preloaded = getPreload();
        if (preloaded) {
            setListing(preloaded);
            setActiveTab('description');
            setActiveImage(preloaded.images?.[0] || FALLBACK_IMAGE);
            setIsLoading(false);
            document.title = `${field(preloaded.title_en, preloaded.title_so) || preloaded.title_en} | Suqafuran`;
        } else {
            setIsLoading(true);
        }

        const loadListingDetails = async () => {
            let data: Listing;
            try {
                data = await listingsService.getListing(id);
            } catch (err) {
                console.error('Failed to load listing details', err);
                if (!preloaded) {
                    setListing(null);
                    setLoadError(true);
                }
                setIsLoading(false);
                return;
            }

            setListing(data);
            setActiveTab('description');
            setActiveImage(data.images && data.images.length > 0 ? data.images[0] : FALLBACK_IMAGE);
            setIsLoading(false);
            document.title = `${field(data.title_en, data.title_so) || data.title_en} | Suqafuran`;

            feedbackService.getListingFeedback(data.id).then(setFeedback).catch(() => setFeedback([]));

            listingsService.getCategories().then((categories) => {
                const cat = (categories || []).find((c: any) => c.id === data.category_id);
                setCategoryName(cat?.name_en || '');
            }).catch(() => {});

            listingsService.getListings({ category_id: data.category_id, limit: 16 }).then(async (sameCategory) => {
                let related = sameCategory.filter((r) => r.id !== data.id);
                if (related.length < 10) {
                    const backfillPool = await listingsService.getListings({ limit: 16 }).catch(() => []);
                    const excludeIds = new Set([data.id, ...related.map((r) => r.id)]);
                    related = [...related, ...backfillPool.filter((r) => !excludeIds.has(r.id))];
                }
                setRelatedListings(related.slice(0, 15));
            }).catch(() => {});
        };
        loadListingDetails();

        return () => {
            document.title = "Suqafuran - Marketplace";
        };
    }, [id]);

    useEffect(() => {
        if (!listing || typeof document === 'undefined') return;

        const productName = field(listing.title_en, listing.title_so) || listing.title_en;
        const schema: Record<string, any> = {
            '@context': 'https://schema.org',
            '@type': 'Product',
            name: productName,
            description: field(listing.description_en, listing.description_so) || listing.description_en,
            image: listing.images && listing.images.length > 0 ? listing.images : undefined,
            sku: String(listing.id),
            offers: {
                '@type': 'Offer',
                price: listing.price,
                priceCurrency: listing.currency || 'KES',
                availability: listing.is_sold || listing.status === 'sold' || listing.status !== 'active'
                    ? 'https://schema.org/OutOfStock'
                    : 'https://schema.org/InStock',
                url: `https://suqafuran.com/listings/${listing.id}`,
            },
        };

        const script = document.createElement('script');
        script.type = 'application/ld+json';
        script.id = 'listing-product-schema';
        script.text = JSON.stringify(schema);

        const existing = document.getElementById('listing-product-schema');
        if (existing) existing.remove();
        document.head.appendChild(script);

        return () => {
            document.getElementById('listing-product-schema')?.remove();
        };
    }, [listing]);

    const handleToggleFavorite = () => {
        if (!listing) return;
        if (!isAuthenticated) {
            openAuthModal('signin');
            return;
        }
        if (!isFavorite) {
            analyticsService.trackClick({
                event_type: 'favorite',
                listing_id: listing.id,
                shop_id: listing.owner_id,
                device_type: analyticsService.getDeviceType(),
            }).catch(() => {});
            trackEvent('Added to Wishlist', { listing_id: listing.id, price: listing.price });
        }
        toggleFavorite(listing.id);
    };

    const handleSubmitReview = async () => {
        if (!listing?.owner) return;
        if (!isAuthenticated) {
            openAuthModal('signin');
            return;
        }
        setSubmittingReview(true);
        setReviewError('');
        try {
            await feedbackService.createFeedback({
                target_user_id: listing.owner_id,
                listing_id: listing.id,
                rating: reviewRating,
                comment: reviewComment.trim() || undefined,
            });
            const refreshed = await feedbackService.getListingFeedback(listing.id);
            setFeedback(refreshed);
            setReviewComment('');
            setReviewRating(5);
        } catch (err: any) {
            console.error('Failed to submit review', err);
            setReviewError(err?.response?.data?.detail || 'Reviews are only available to buyers who have contacted the seller or completed a deal.');
        } finally {
            setSubmittingReview(false);
        }
    };

    const handleSubmitReport = async () => {
        if (!listing || !reportReason) return;
        if (!isAuthenticated) {
            openAuthModal('signin');
            return;
        }
        try {
            const sellerId = listing.user_id || (listing as any).owner_id || (listing as any).seller_id;
            try {
                await api.post('/trust-ops/reports', {
                    listing_id: listing.id,
                    reported_user_id: sellerId || null,
                    reason: `Product Report: ${reportReason}`,
                    description: reportDescription.trim() || `Reported product "${listing.title}"`,
                    risk_score: reportReason.includes('fraud') || reportReason.includes('deposit') || reportReason.includes('phishing') ? 85 : 50,
                });
            } catch {
                await api.post('/listings/report', {
                    listing_id: listing.id,
                    reason: reportReason,
                    description: reportDescription.trim() || undefined,
                });
            }
            setShowReportModal(false);
            setReportReason('');
            setReportDescription('');
            alert('Thank you for your report. Our Trust & Safety moderation team will review this listing shortly.');
        } catch (err: any) {
            console.error('Failed to submit report', err);
            alert(err?.response?.data?.detail || 'Failed to submit report. Please try again.');
        }
    };

    const handleOfferSubmit = async () => {
        if (!listing) return;
        if (!isAuthenticated) {
            openAuthModal('signin');
            return;
        }
        const numericAmount = parseFloat(offerAmount);
        if (isNaN(numericAmount) || numericAmount <= 0) {
            setOfferError('Please enter a valid offer amount');
            return;
        }
        setSubmittingOffer(true);
        setOfferError('');
        try {
            await offersService.createOffer(listing.id, numericAmount, offerMessage.trim() || undefined);
            setOfferSuccess(true);
            trackEvent('Offer Submitted', {
                listing_id: listing.id,
                amount: numericAmount,
                original_price: listing.price,
            });
            trackContactSeller({
                method: 'offer',
                item_id: listing.id,
                seller_id: listing.owner_id,
            });
        } catch (err: any) {
            console.error('Failed to submit offer', err);
            setOfferError(err?.response?.data?.detail || 'Failed to submit offer. Please try again.');
        } finally {
            setSubmittingOffer(false);
        }
    };

    const ratingAvg = averageRating(feedback);

    const ratingBreakdown = [5, 4, 3, 2, 1].map((star) => {
        const count = feedback.filter((f) => Math.round(f.rating) === star).length;
        return { star, count, pct: feedback.length > 0 ? Math.round((count / feedback.length) * 100) : 0 };
    });

    const galleryTouchStartX = useRef<number | null>(null);
    const galleryTouchDeltaX = useRef(0);

    const goToImage = (delta: number) => {
        if (!listing?.images || listing.images.length <= 1) return;
        const currentIndex = Math.max(0, listing.images.indexOf(activeImage));
        const nextIndex = (currentIndex + delta + listing.images.length) % listing.images.length;
        setActiveImage(listing.images[nextIndex]);
    };

    const handleGalleryTouchStart = (e: React.TouchEvent) => {
        galleryTouchStartX.current = e.touches[0].clientX;
        galleryTouchDeltaX.current = 0;
    };

    const handleGalleryTouchMove = (e: React.TouchEvent) => {
        if (galleryTouchStartX.current === null) return;
        galleryTouchDeltaX.current = e.touches[0].clientX - galleryTouchStartX.current;
    };

    const handleGalleryTouchEnd = () => {
        const SWIPE_THRESHOLD = 50;
        if (galleryTouchDeltaX.current > SWIPE_THRESHOLD) goToImage(-1);
        else if (galleryTouchDeltaX.current < -SWIPE_THRESHOLD) goToImage(1);
        galleryTouchStartX.current = null;
        galleryTouchDeltaX.current = 0;
    };

    const shareTitle = listing ? (field(listing.title_en, listing.title_so) || listing.title_en) : '';
    const shareUrl = typeof window !== 'undefined' ? `https://suqafuran.com${window.location.pathname}${window.location.search}` : '';

    const handleNativeShare = async () => {
        if (listing) {
            trackShare({
                method: nativeFileService.isNative() ? 'native_share' : (navigator.share ? 'native_share' : 'copy_link'),
                content_type: 'listing',
                item_id: listing.id,
            });
        }
        if (nativeFileService.isNative()) {
            try {
                await nativeFileService.shareLink(shareUrl, shareTitle);
            } catch (err) {}
            return;
        }
        if (navigator.share) {
            try {
                await navigator.share({ title: shareTitle, url: shareUrl });
            } catch (err) {}
            return;
        }
        try {
            await navigator.clipboard.writeText(shareUrl);
            setLinkCopied(true);
            setTimeout(() => setLinkCopied(false), 2000);
        } catch (err) {
            console.error('Failed to copy link', err);
        }
    };

    const shareToX = () => {
        if (listing) {
            trackShare({
                method: 'x',
                content_type: 'listing',
                item_id: listing.id,
            });
        }
        const url = `https://twitter.com/intent/tweet?url=${encodeURIComponent(shareUrl)}&text=${encodeURIComponent(shareTitle)}`;
        window.open(url, '_blank', 'noopener,noreferrer');
    };

    const shareToWhatsApp = () => {
        if (listing) {
            trackShare({
                method: 'whatsapp',
                content_type: 'listing',
                item_id: listing.id,
            });
        }
        const url = `https://wa.me/?text=${encodeURIComponent(`${shareTitle} ${shareUrl}`)}`;
        window.open(url, '_blank', 'noopener,noreferrer');
    };

    if (isLoading) {
        return (
            <div className="mx-auto max-w-[1440px] px-4 py-8 sm:px-6 lg:px-8 animate-pulse space-y-8 pb-24">
                <div className="h-6 w-32 bg-gray-200 dark:bg-neutral-900 rounded-full" />
                <div className="grid grid-cols-1 md:grid-cols-3 gap-8">
                    <div className="md:col-span-1 aspect-square bg-gray-200 dark:bg-neutral-900 rounded-lg" />
                    <div className="md:col-span-2 space-y-6">
                        <div className="h-8 bg-gray-200 dark:bg-neutral-900 rounded-xl" />
                        <div className="h-6 w-1/4 bg-gray-200 dark:bg-neutral-900 rounded-xl" />
                        <div className="h-24 bg-gray-200 dark:bg-neutral-900 rounded-xl" />
                    </div>
                </div>
            </div>
        );
    }

    if (!listing) {
        return (
            <div className="min-h-[50vh] flex flex-col items-center justify-center gap-4">
                <p className="font-bold text-gray-500">
                    {loadError ? 'Could not load this listing. Please try again.' : 'Listing not found'}
                </p>
                <Link href="/" className="text-primary font-black hover:underline">Go Home</Link>
            </div>
        );
    }

    const isUnderReview =
        listing.status === 'pending' ||
        (listing as any).moderation_status === 'pending' ||
        (listing as any).approval_status === 'pending';
    const isRejected =
        listing.status === 'rejected' ||
        listing.status === 'closed' ||
        (listing as any).moderation_status === 'rejected' ||
        (listing as any).approval_status === 'rejected';
    const isSold = !isUnderReview && !isRejected && Boolean(listing.is_sold || listing.status === 'sold');
    const sellerName = listing.owner?.business_name || listing.owner?.full_name || 'Shop';
    const sellerSlug = listing.owner ? makeShopSlug(sellerName, listing.owner_id) : '';
    const hasDiscount = typeof listing.compare_at_price === 'number' && listing.compare_at_price > (listing.price ?? 0);
    const discountPct = hasDiscount ? Math.round((1 - (listing.price ?? 0) / (listing.compare_at_price as number)) * 100) : 0;

    return (
        <div className="pb-36 md:pb-8 bg-gray-50 dark:bg-black min-h-screen">
            <div className="mx-auto max-w-[1440px] px-4 py-6 sm:px-6 lg:px-8 space-y-6">
                {/* Header Navigation */}
                <button
                    onClick={() => router.back()}
                    className="inline-flex items-center gap-2 text-sm font-semibold text-gray-600 hover:text-gray-900 dark:text-neutral-300 dark:hover:text-white"
                >
                    <ArrowLeft className="h-4 w-4" />
                    <span>Back</span>
                </button>

                <div className="grid grid-cols-1 md:grid-cols-5 gap-8 bg-white dark:bg-neutral-950 rounded-2xl p-4 md:p-8">
                    {/* Left: Image gallery */}
                    <div className="md:col-span-2 space-y-3">
                        <div
                            className="aspect-square overflow-hidden rounded-xl border border-gray-200 dark:border-neutral-800 bg-gray-100 dark:bg-neutral-900 relative touch-pan-y"
                            onTouchStart={handleGalleryTouchStart}
                            onTouchMove={handleGalleryTouchMove}
                            onTouchEnd={handleGalleryTouchEnd}
                        >
                            <img
                                src={optimizeCloudinaryUrl(activeImage, { width: 900 }) || activeImage}
                                alt={field(listing.title_en, listing.title_so)}
                                loading="eager"
                                {...({ fetchpriority: 'high' } as any)}
                                decoding="async"
                                className="h-full w-full object-cover"
                            />
                            {isUnderReview && (
                                <div className="absolute inset-0 bg-amber-950/35 flex items-center justify-center">
                                    <span className="bg-amber-500 text-white font-black text-sm px-4 py-1.5 rounded-full uppercase tracking-wide shadow-md">
                                        Under Review
                                    </span>
                                </div>
                            )}
                            {isRejected && (
                                <div className="absolute inset-0 bg-red-950/40 flex items-center justify-center">
                                    <span className="bg-red-600 text-white font-black text-sm px-4 py-1.5 rounded-full uppercase tracking-wide shadow-md">
                                        Not Approved
                                    </span>
                                </div>
                            )}
                            {isSold && (
                                <div className="absolute inset-0 bg-black/40 flex items-center justify-center">
                                    <span className="bg-white text-gray-900 font-black text-sm px-4 py-1.5 rounded-full uppercase tracking-wide">Sold</span>
                                </div>
                            )}
                        </div>
                        {listing.images && listing.images.length > 1 && (
                            <>
                                <div className="flex md:hidden justify-center gap-1.5">
                                    {listing.images.slice(0, 8).map((img, idx) => (
                                        <button
                                            key={idx}
                                            onClick={() => setActiveImage(img)}
                                            aria-label={`Go to image ${idx + 1}`}
                                            className={`h-1.5 rounded-full transition-all ${activeImage === img ? 'w-4 bg-orange-500' : 'w-1.5 bg-gray-300 dark:bg-neutral-700'}`}
                                        />
                                    ))}
                                </div>
                                <div className="hidden md:flex gap-2 overflow-x-auto pb-1">
                                    {listing.images.slice(0, 6).map((img, idx) => (
                                        <button
                                            key={idx}
                                            onClick={() => setActiveImage(img)}
                                            className={`h-16 w-16 rounded-lg overflow-hidden border-2 transition-all shrink-0 ${activeImage === img ? 'border-orange-500' : 'border-gray-200 dark:border-neutral-800'}`}
                                        >
                                            <img src={optimizeCloudinaryUrl(img, { width: 100 }) || img} alt="" loading="lazy" decoding="async" className="h-full w-full object-cover" />
                                        </button>
                                    ))}
                                </div>
                            </>
                        )}
                    </div>

                    {/* Right: Info + Action panel */}
                    <div className="md:col-span-3 space-y-5">
                        {isUnderReview && (
                            <div className="rounded-2xl border border-amber-300 bg-amber-50 dark:bg-amber-950/30 dark:border-amber-800 p-4 space-y-1">
                                <p className="text-sm font-black text-amber-900 dark:text-amber-300">
                                    Under Review — Pending Verification &amp; Approval
                                </p>
                                <p className="text-xs text-amber-800 dark:text-amber-200/80 leading-relaxed">
                                    This product is currently under review and will not be published to the marketplace until it is verified and approved.
                                </p>
                            </div>
                        )}
                        {isRejected && (
                            <div className="rounded-2xl border border-red-300 bg-red-50 dark:bg-red-950/30 dark:border-red-800 p-4 space-y-1">
                                <p className="text-sm font-black text-red-900 dark:text-red-300">
                                    Listing Not Approved
                                </p>
                                <p className="text-xs text-red-800 dark:text-red-200/80 leading-relaxed">
                                    This product did not pass verification and is not visible to buyers.
                                </p>
                            </div>
                        )}
                        <div>
                            {categoryName && (
                                <div className="text-xs font-bold text-orange-600 dark:text-orange-400 uppercase tracking-wide mb-1.5">
                                    {categoryName}
                                </div>
                            )}
                            <h1 className="text-xl md:text-2xl font-black text-gray-900 dark:text-white leading-tight mb-2">
                                {field(listing.title_en, listing.title_so)}
                            </h1>

                            <div className="flex items-center gap-3 flex-wrap">
                                {ratingAvg !== null ? (
                                    <div className="flex items-center gap-2">
                                        <div className="flex items-center gap-0.5">
                                            {Array.from({ length: 5 }).map((_, i) => (
                                                <Star key={i} className={`h-4 w-4 ${i < Math.round(ratingAvg) ? 'fill-amber-400 text-amber-400' : 'text-gray-300 dark:text-neutral-300'}`} />
                                            ))}
                                        </div>
                                        <span className="text-sm font-semibold text-gray-700 dark:text-neutral-200">
                                            {ratingAvg.toFixed(1)} ({feedback.length} {feedback.length === 1 ? 'review' : 'reviews'})
                                        </span>
                                    </div>
                                ) : (
                                    <span className="text-sm text-gray-500 dark:text-neutral-300">No ratings yet</span>
                                )}
                                {typeof listing.views === 'number' && (
                                    <span className="flex items-center gap-1 text-xs text-gray-400 dark:text-neutral-400">
                                        <Eye className="h-3.5 w-3.5" /> {listing.views} views
                                    </span>
                                )}
                            </div>
                        </div>

                        {/* Price */}
                        <div className="flex items-baseline gap-2 flex-wrap">
                            <span className="text-3xl font-black text-gray-900 dark:text-white">
                                {formatConvertedPrice(listing?.price ?? 0, listing.currency || 'KES', displayCurrency)}
                            </span>
                            {hasDiscount && (
                                <>
                                    <span className="text-sm text-gray-400 dark:text-neutral-400 line-through">
                                        {formatConvertedPrice(listing.compare_at_price as number, listing.currency || 'KES', displayCurrency)}
                                    </span>
                                    <span className="text-xs font-bold text-white bg-red-500 px-2 py-1 rounded-full">
                                        {discountPct}% OFF
                                    </span>
                                </>
                            )}
                            {listing.is_negotiable && (
                                <span className="text-xs font-bold text-gray-500 dark:text-neutral-300 bg-gray-100 dark:bg-neutral-900 px-2 py-1 rounded-full">Negotiable</span>
                            )}
                        </div>

                        {/* Secondary links */}
                        <div className="flex items-center gap-4 text-sm">
                            {listing.owner && (
                                <Link href={`/shop/${sellerSlug}`} className="flex items-center gap-1.5 font-semibold text-gray-700 dark:text-neutral-200 hover:text-orange-600 dark:hover:text-orange-400">
                                    <Store className="h-4 w-4" /> View Shop
                                </Link>
                            )}
                            <button
                                onClick={handleToggleFavorite}
                                className={`flex items-center gap-1.5 font-semibold ${isFavorite ? 'text-red-500' : 'text-gray-700 dark:text-neutral-200 hover:text-red-500'}`}
                            >
                                <Heart className={`h-4 w-4 ${isFavorite ? 'fill-current' : ''}`} />
                                {isFavorite ? 'Saved' : 'Save Item'}
                            </button>
                        </div>

                        {/* Primary CTAs (desktop) */}
                        {!isSold && !isUnderReview && !isRejected && (
                            <div className="space-y-3">
                                <div className="hidden md:flex gap-3">
                                    <button
                                        onClick={handleAddToCart}
                                        className={`flex-1 flex items-center justify-center gap-2 rounded-full border-2 font-black py-3.5 text-base transition-all ${
                                            addedToCart
                                                ? 'bg-emerald-600 border-emerald-600 text-white'
                                                : 'border-slate-900 dark:border-white text-slate-900 dark:text-white hover:bg-slate-900 hover:text-white dark:hover:bg-white dark:hover:text-black'
                                        }`}
                                    >
                                        <ShoppingCart className="h-5 w-5" />
                                        {addedToCart ? 'Added to Cart ✓' : 'Add to Cart'}
                                    </button>
                                    <Link
                                        href={`/messages?userId=${listing.owner_id}&productId=${listing.id}`}
                                        onClick={() => {
                                            analyticsService.trackClick({
                                                event_type: 'chat',
                                                listing_id: listing.id,
                                                shop_id: listing.owner_id,
                                                device_type: analyticsService.getDeviceType(),
                                            }).catch(() => {});
                                            attributionService.trackLead({
                                                product_id: listing.id,
                                                seller_id: listing.owner_id,
                                                contact_channel: 'internal_message',
                                            });
                                            trackStartChat({
                                                item_id: listing.id,
                                                item_name: field(listing.title_en, listing.title_so) || listing.title_en,
                                                seller_id: listing.owner_id,
                                            });
                                            trackContactSeller({
                                                method: 'chat',
                                                item_id: listing.id,
                                                seller_id: listing.owner_id,
                                            });
                                        }}
                                        className="flex-1 flex items-center justify-center gap-2 rounded-full bg-orange-500 hover:bg-orange-600 text-white font-black py-3.5 text-base transition-colors shadow-md shadow-orange-500/20"
                                    >
                                        <MessageSquare className="h-5 w-5" />
                                        Chat with Seller
                                    </Link>
                                    <button
                                        onClick={() => {
                                            setOfferSuccess(false);
                                            setOfferError('');
                                            setOfferAmount(String(listing.price || ''));
                                            setShowOfferModal(true);
                                        }}
                                        className="px-5 flex items-center justify-center gap-2 rounded-full border-2 border-orange-500 text-orange-600 dark:text-orange-400 hover:bg-orange-50 dark:hover:bg-orange-500/10 font-black py-3.5 text-base transition-colors"
                                    >
                                        <Tag className="h-5 w-5" />
                                        Make Offer
                                    </button>
                                </div>
                            </div>
                        )}

                        {/* Direct Deal Safety Card */}
                        <div className="bg-amber-50/70 dark:bg-amber-950/20 border border-amber-200/80 dark:border-amber-800/40 rounded-2xl p-4 space-y-2">
                            <div className="flex items-center gap-2 text-amber-800 dark:text-amber-400 font-bold text-xs uppercase tracking-wider">
                                <ShieldCheck className="h-4 w-4" />
                                Direct Peer-to-Peer Deal Safety
                            </div>
                            <ul className="text-xs text-amber-900/90 dark:text-amber-200/80 space-y-1 list-disc list-inside">
                                <li>Meet in person in a safe, public place.</li>
                                <li>Inspect the item thoroughly before paying.</li>
                                <li>Pay the seller directly via Cash or direct M-Pesa.</li>
                                <li>Never send advance deposits or transport fees before seeing the item.</li>
                            </ul>
                        </div>

                        {/* Trust badges */}
                        <div className="flex items-center gap-4 flex-wrap text-xs font-semibold text-gray-600 dark:text-neutral-300">
                            <span className="flex items-center gap-1">
                                <Check className="h-3.5 w-3.5 text-green-600" /> Direct in-person deal
                            </span>
                            {listing.owner?.is_verified && (
                                <span className="flex items-center gap-1">
                                    <ShieldCheck className="h-3.5 w-3.5 text-green-600" /> Seller verified
                                </span>
                            )}
                            <span className="flex items-center gap-1">
                                <Check className="h-3.5 w-3.5 text-green-600" /> In-app communication logged
                            </span>
                        </div>

                        {/* Location chip */}
                        <div className="flex items-center gap-1.5 text-xs text-gray-500 dark:text-neutral-300">
                            <MapPin className="h-3.5 w-3.5" /> {listing.location || 'Kenya'}
                        </div>

                        {/* Share + Report */}
                        <div className="flex items-center justify-between border-t border-gray-200 dark:border-neutral-800 pt-3">
                            <div className="flex items-center gap-2">
                                <span className="text-xs font-semibold text-gray-700 dark:text-neutral-200 mr-1">Share:</span>
                                <button
                                    onClick={handleNativeShare}
                                    aria-label={linkCopied ? 'Link copied' : 'Share this listing'}
                                    className="h-8 w-8 rounded-full border border-gray-200 dark:border-neutral-800 flex items-center justify-center hover:bg-gray-50 dark:hover:bg-neutral-900 transition-all"
                                >
                                    {linkCopied ? <Check className="h-4 w-4 text-green-600" /> : <Share2 className="h-4 w-4 text-blue-600" />}
                                </button>
                                <button
                                    onClick={shareToX}
                                    aria-label="Share on X"
                                    className="h-8 w-8 rounded-full border border-gray-200 dark:border-neutral-800 flex items-center justify-center hover:bg-gray-50 dark:hover:bg-neutral-900 transition-all"
                                >
                                    <X className="h-4 w-4 text-gray-900 dark:text-white" />
                                </button>
                                <button
                                    onClick={shareToWhatsApp}
                                    aria-label="Share on WhatsApp"
                                    className="h-8 w-8 rounded-full border border-gray-200 dark:border-neutral-800 flex items-center justify-center hover:bg-gray-50 dark:hover:bg-neutral-900 transition-all"
                                >
                                    <img src="/whatsapp-icon.png" alt="" className="h-4 w-4" />
                                </button>
                            </div>
                            <button
                                onClick={() => setShowReportModal(true)}
                                className="text-xs text-gray-500 dark:text-neutral-300 hover:underline font-medium flex items-center gap-1"
                            >
                                <AlertTriangle className="h-3 w-3" />
                                Report
                            </button>
                        </div>
                    </div>
                </div>

                {/* Detail Tabs */}
                <div className="bg-white dark:bg-neutral-950 rounded-2xl p-4 md:p-8">
                    <div className="flex gap-6 border-b border-gray-200 dark:border-neutral-800 mb-5">
                        {([
                            { key: 'description', label: 'Description' },
                            { key: 'specs', label: 'Specs' },
                            { key: 'seller', label: 'Seller' },
                        ] as { key: DetailTab; label: string }[]).map((tab) => (
                            <button
                                key={tab.key}
                                onClick={() => setActiveTab(tab.key)}
                                className={`pb-3 text-sm font-bold border-b-2 transition-colors ${activeTab === tab.key ? 'border-orange-500 text-gray-900 dark:text-white' : 'border-transparent text-gray-400 dark:text-neutral-400 hover:text-gray-600 dark:hover:text-neutral-200'}`}
                            >
                                {tab.label}
                            </button>
                        ))}
                    </div>

                    {activeTab === 'description' && (
                        <p className="text-sm text-gray-700 dark:text-neutral-200 whitespace-pre-line leading-relaxed">
                            {field(listing.description_en, listing.description_so)}
                        </p>
                    )}

                    {activeTab === 'specs' && (
                        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-8 gap-y-3">
                            {[
                                ['Condition', listing.condition],
                                ['Category', categoryName || '—'],
                                ['Location', listing.location],
                                ['Posted', new Date(listing.created_at).toLocaleDateString()],
                                ['Negotiable', listing.is_negotiable ? 'Yes' : 'No'],
                            ].map(([label, value]) => (
                                <div key={label} className="flex justify-between border-b border-gray-100 dark:border-neutral-800 pb-2">
                                    <dt className="text-sm text-gray-500 dark:text-neutral-300">{label}</dt>
                                    <dd className="text-sm font-semibold text-gray-900 dark:text-white">{value}</dd>
                                </div>
                            ))}
                        </dl>
                    )}

                    {activeTab === 'seller' && listing.owner && (
                        <div className="flex items-start justify-between gap-4 flex-wrap">
                            <div className="flex items-center gap-3">
                                <div className="h-12 w-12 rounded-full bg-gradient-to-br from-orange-400 to-orange-600 flex items-center justify-center text-white font-bold">
                                    {sellerName.charAt(0).toUpperCase()}
                                </div>
                                <div>
                                    <div className="flex items-center gap-1.5">
                                        <span className="font-bold text-gray-900 dark:text-white">{sellerName}</span>
                                        {listing.owner.is_verified && <ShieldCheck className="h-4 w-4 text-green-600 dark:text-green-400" />}
                                    </div>
                                    <div className="text-xs text-gray-500 dark:text-neutral-300">
                                        {ratingAvg !== null ? `${ratingAvg.toFixed(1)} rated seller` : 'New seller'}
                                    </div>
                                </div>
                            </div>
                            <div className="flex gap-2">
                                <Link
                                    href={`/messages?userId=${listing.owner_id}&productId=${listing.id}`}
                                    onClick={() => {
                                        trackStartChat({
                                            item_id: listing.id,
                                            item_name: field(listing.title_en, listing.title_so) || listing.title_en,
                                            seller_id: listing.owner_id,
                                        });
                                        trackContactSeller({
                                            method: 'chat',
                                            item_id: listing.id,
                                            seller_id: listing.owner_id,
                                        });
                                    }}
                                    className="flex items-center gap-1.5 bg-gray-100 dark:bg-neutral-900 hover:bg-gray-200 dark:hover:bg-neutral-800 border border-gray-200 dark:border-neutral-800 rounded-full px-4 py-2 text-xs font-bold text-gray-700 dark:text-neutral-200 transition-all"
                                >
                                    <MessageSquare className="h-3.5 w-3.5 text-orange-500" /> Chat
                                </Link>
                                <Link href={`/shop/${sellerSlug}`} className="flex items-center gap-1.5 bg-orange-500 hover:bg-orange-600 rounded-full px-4 py-2 text-xs font-bold text-white transition-all">
                                    <Store className="h-3.5 w-3.5" /> View Shop
                                </Link>
                            </div>
                        </div>
                    )}
                </div>

                {/* Ratings & Reviews */}
                <div className="bg-white dark:bg-neutral-950 rounded-2xl p-4 md:p-8">
                    <h2 className="text-lg font-black text-gray-900 dark:text-white mb-6">Ratings & Reviews</h2>

                    <div className="grid grid-cols-1 md:grid-cols-5 gap-8">
                        <div className="md:col-span-2 flex md:flex-col items-center md:items-start gap-4 md:gap-2">
                            <div className="text-4xl font-black text-gray-900 dark:text-white">
                                {ratingAvg !== null ? ratingAvg.toFixed(1) : '—'}
                            </div>
                            <div>
                                <div className="flex items-center gap-0.5 mb-1">
                                    {Array.from({ length: 5 }).map((_, i) => (
                                        <Star key={i} className={`h-4 w-4 ${ratingAvg !== null && i < Math.round(ratingAvg) ? 'fill-amber-400 text-amber-400' : 'text-gray-300 dark:text-neutral-300'}`} />
                                    ))}
                                </div>
                                <div className="text-xs text-gray-500 dark:text-neutral-300">{feedback.length} {feedback.length === 1 ? 'review' : 'reviews'}</div>
                            </div>
                        </div>

                        <div className="md:col-span-3 space-y-1.5">
                            {ratingBreakdown.map(({ star, count, pct }) => (
                                <div key={star} className="flex items-center gap-2 text-xs">
                                    <span className="flex items-center gap-0.5 w-8 shrink-0 font-semibold text-gray-600 dark:text-neutral-300">
                                        {star} <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
                                    </span>
                                    <div className="flex-1 h-2 rounded-full bg-gray-100 dark:bg-neutral-900 overflow-hidden">
                                        <div className="h-full bg-amber-400" style={{ width: `${pct}%` }} />
                                    </div>
                                    <span className="w-6 text-right text-gray-400 dark:text-neutral-400 shrink-0">{count}</span>
                                </div>
                            ))}
                        </div>
                    </div>

                    {feedback.length > 0 && (
                        <div className="space-y-4 mt-8 pt-6 border-t border-gray-100 dark:border-neutral-800">
                            {feedback.slice(0, 5).map((f) => (
                                <div key={f.id} className="pb-4 border-b border-gray-100 dark:border-neutral-800 last:border-b-0">
                                    <div className="flex items-center gap-2 mb-2">
                                        {Array.from({ length: 5 }).map((_, i) => (
                                            <Star key={i} className={`h-3.5 w-3.5 ${i < f.rating ? 'fill-amber-400 text-amber-400' : 'text-gray-300 dark:text-neutral-300'}`} />
                                        ))}
                                        <span className="text-xs text-gray-400 dark:text-neutral-400 ml-1">{new Date(f.created_at).toLocaleDateString()}</span>
                                    </div>
                                    {f.comment && <p className="text-sm text-gray-700 dark:text-neutral-200">{f.comment}</p>}
                                </div>
                            ))}
                        </div>
                    )}

                    {/* Write a review */}
                    <div className="mt-8 pt-6 border-t border-gray-100 dark:border-neutral-800">
                        <h3 className="text-sm font-bold text-gray-900 dark:text-white mb-3">Write a review</h3>
                        <p className="text-xs text-gray-500 dark:text-neutral-400 mb-3">
                            Verified reviews are available to buyers who have chatted with the seller or completed an in-person deal.
                        </p>
                        <div className="flex items-center gap-1 mb-3">
                            {Array.from({ length: 5 }).map((_, i) => (
                                <button key={i} onClick={() => setReviewRating(i + 1)} aria-label={`Rate ${i + 1} stars`}>
                                    <Star className={`h-6 w-6 transition-colors ${i < reviewRating ? 'fill-amber-400 text-amber-400' : 'text-gray-300 dark:text-neutral-300'}`} />
                                </button>
                            ))}
                        </div>
                        <textarea
                            value={reviewComment}
                            onChange={(e) => setReviewComment(e.target.value)}
                            placeholder="Share your experience with this item or seller..."
                            rows={3}
                            className="w-full rounded-xl border border-gray-200 dark:border-neutral-800 dark:bg-neutral-900 dark:text-white px-4 py-3 text-sm focus:outline-none focus:border-orange-500 resize-none mb-2"
                        />
                        {reviewError && (
                            <p className="text-xs text-red-500 mb-2">{reviewError}</p>
                        )}
                        <button
                            onClick={handleSubmitReview}
                            disabled={submittingReview}
                            className="rounded-full bg-orange-500 hover:bg-orange-600 disabled:opacity-50 text-white font-bold text-sm px-6 py-2.5 transition-colors"
                        >
                            {submittingReview ? 'Submitting...' : 'Submit Review'}
                        </button>
                    </div>
                </div>

                {/* Related Listings */}
                {relatedListings.length > 0 && (
                    <div>
                        <h2 className="text-lg font-bold text-gray-900 dark:text-white mb-4">Related Listings</h2>
                        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-5">
                            {relatedListings.map(rel => (
                                <ProductCard key={rel.id} listing={rel} />
                            ))}
                        </div>
                    </div>
                )}
            </div>

            {/* Sticky mobile action bar */}
            {!isSold && !isUnderReview && !isRejected && (
                <div className="md:hidden fixed bottom-0 inset-x-0 z-40 bg-white/95 dark:bg-neutral-950/95 backdrop-blur-md border-t border-slate-200 dark:border-neutral-800 px-3 py-2 pb-[max(0.75rem,env(safe-area-inset-bottom))] flex items-center gap-2 shadow-[0_-4px_20px_rgba(0,0,0,0.08)]">
                    <div className="flex-shrink-0 flex flex-col justify-center pr-1 max-w-[85px] min-[380px]:max-w-none">
                        <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 dark:text-neutral-500 leading-none mb-0.5">Price</span>
                        <div className="text-xs min-[360px]:text-sm font-black text-slate-900 dark:text-white whitespace-nowrap truncate">
                            {formatConvertedPrice(listing?.price ?? 0, listing.currency || 'KES', displayCurrency)}
                        </div>
                    </div>
                    <button
                        onClick={handleAddToCart}
                        aria-label={addedToCart ? 'Added to Cart' : 'Add to Cart'}
                        className={`h-11 px-2.5 min-[360px]:px-3 rounded-xl border flex items-center justify-center font-bold text-xs shrink-0 transition-all ${
                            addedToCart
                                ? 'bg-emerald-600 border-emerald-600 text-white shadow-xs'
                                : 'border-slate-300 dark:border-neutral-700 text-slate-800 dark:text-white hover:bg-slate-100 dark:hover:bg-neutral-900'
                        }`}
                    >
                        <ShoppingCart className="h-4 w-4 shrink-0" />
                        <span className="ml-1 hidden min-[360px]:inline whitespace-nowrap">{addedToCart ? 'Added' : 'Cart'}</span>
                    </button>
                    <button
                        onClick={() => {
                            setOfferSuccess(false);
                            setOfferError('');
                            setOfferAmount(String(listing.price || ''));
                            setShowOfferModal(true);
                        }}
                        className="flex-1 h-11 px-2 min-[360px]:px-2.5 min-w-0 flex items-center justify-center gap-1.5 rounded-xl border-2 border-orange-500 text-orange-600 dark:text-orange-400 font-extrabold text-[11px] min-[360px]:text-xs active:scale-95 transition-transform whitespace-nowrap shadow-xs hover:bg-orange-50 dark:hover:bg-orange-950/20"
                    >
                        <Tag className="h-3.5 w-3.5 shrink-0" />
                        <span className="truncate">Make Offer</span>
                    </button>
                    <Link
                        href={`/messages?userId=${listing.owner_id}&productId=${listing.id}`}
                        onClick={() => {
                            analyticsService.trackClick({
                                event_type: 'chat',
                                listing_id: listing.id,
                                shop_id: listing.owner_id,
                                device_type: analyticsService.getDeviceType(),
                            }).catch(() => {});
                            attributionService.trackLead({
                                product_id: listing.id,
                                seller_id: listing.owner_id,
                                contact_channel: 'internal_message',
                            });
                            trackStartChat({
                                item_id: listing.id,
                                item_name: field(listing.title_en, listing.title_so) || listing.title_en,
                                seller_id: listing.owner_id,
                            });
                            trackContactSeller({
                                method: 'chat',
                                item_id: listing.id,
                                seller_id: listing.owner_id,
                            });
                        }}
                        className="flex-1 h-11 px-2.5 min-[360px]:px-3 min-w-0 flex items-center justify-center gap-1.5 rounded-xl bg-orange-500 hover:bg-orange-600 text-white font-extrabold text-[11px] min-[360px]:text-xs active:scale-95 transition-transform whitespace-nowrap shadow-xs shadow-orange-500/25"
                    >
                        <MessageSquare className="h-3.5 w-3.5 shrink-0" />
                        <span className="truncate">Chat with Seller</span>
                    </Link>
                </div>
            )}

            {/* Make Offer Modal */}
            {showOfferModal && (
                <div className="fixed inset-0 z-[100] bg-black/60 backdrop-blur-xs flex items-end md:items-center justify-center p-0 md:p-4 animate-in fade-in duration-200">
                    <div className="bg-white dark:bg-neutral-950 rounded-t-3xl md:rounded-2xl w-full md:max-w-lg p-6 space-y-4 max-h-[90vh] overflow-y-auto pb-[max(1.75rem,env(safe-area-inset-bottom))] shadow-2xl">
                        {offerSuccess ? (
                            <div className="text-center py-6 space-y-3">
                                <CheckCircle2 className="h-12 w-12 text-green-500 mx-auto" />
                                <h2 className="text-lg font-bold text-gray-900 dark:text-white">Offer sent to seller</h2>
                                <p className="text-sm text-gray-500 dark:text-neutral-300">
                                    Your offer has been submitted. The seller will receive a notification and can respond directly in chat.
                                </p>
                                <button
                                    onClick={() => setShowOfferModal(false)}
                                    className="mt-2 rounded-full bg-orange-500 hover:bg-orange-600 text-white font-bold text-sm px-6 py-2.5 transition-colors"
                                >
                                    Done
                                </button>
                            </div>
                        ) : (
                            <>
                                <div className="flex items-center justify-between">
                                    <h2 className="text-lg font-bold text-gray-900 dark:text-white">Make an Offer</h2>
                                    <button
                                        onClick={() => setShowOfferModal(false)}
                                        className="text-gray-400 hover:text-gray-600 dark:hover:text-white"
                                    >
                                        <X className="h-5 w-5" />
                                    </button>
                                </div>
                                <div className="flex items-center justify-between bg-gray-50 dark:bg-neutral-900 rounded-xl p-3">
                                    <span className="text-sm font-semibold text-gray-700 dark:text-neutral-200">
                                        {field(listing.title_en, listing.title_so)}
                                    </span>
                                    <span className="text-sm font-black text-gray-900 dark:text-white">
                                        Listed: {formatConvertedPrice(listing.price ?? 0, listing.currency || 'KES', displayCurrency)}
                                    </span>
                                </div>
                                <div>
                                    <label className="block text-sm font-semibold text-gray-700 dark:text-neutral-200 mb-2">
                                        Your Offer Amount ({listing.currency || 'KES'})
                                    </label>
                                    <input
                                        type="number"
                                        value={offerAmount}
                                        onChange={(e) => setOfferAmount(e.target.value)}
                                        placeholder="Enter amount"
                                        min="1"
                                        className="w-full px-4 py-2.5 rounded-xl border border-gray-300 dark:border-neutral-800 dark:bg-neutral-900 dark:text-white focus:outline-none focus:border-orange-500 font-bold text-base"
                                    />
                                </div>
                                <div>
                                    <label className="block text-sm font-semibold text-gray-700 dark:text-neutral-200 mb-2">
                                        Message to seller (optional)
                                    </label>
                                    <textarea
                                        value={offerMessage}
                                        onChange={(e) => setOfferMessage(e.target.value)}
                                        placeholder="Add a polite note to explain your offer..."
                                        rows={3}
                                        className="w-full px-4 py-2 rounded-xl border border-gray-300 dark:border-neutral-800 dark:bg-neutral-900 dark:text-white focus:outline-none focus:border-orange-500 resize-none text-sm"
                                    />
                                </div>
                                {offerError && (
                                    <p className="text-sm text-red-600 dark:text-red-400 font-semibold">{offerError}</p>
                                )}
                                <div className="flex gap-3 pt-2">
                                    <button
                                        onClick={() => setShowOfferModal(false)}
                                        className="flex-1 px-4 py-2.5 rounded-xl border border-gray-300 dark:border-neutral-800 text-gray-700 dark:text-neutral-200 font-semibold hover:bg-gray-50 dark:hover:bg-neutral-900 transition-all text-sm"
                                    >
                                        Cancel
                                    </button>
                                    <button
                                        onClick={handleOfferSubmit}
                                        disabled={!offerAmount || submittingOffer}
                                        className="flex-1 px-4 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 disabled:bg-gray-300 text-white font-bold transition-all text-sm"
                                    >
                                        {submittingOffer ? 'Submitting...' : 'Send Offer'}
                                    </button>
                                </div>
                            </>
                        )}
                    </div>
                </div>
            )}

            {/* Report Listing Modal */}
            {showReportModal && (
                <div className="fixed inset-0 z-[100] bg-black/60 backdrop-blur-xs flex items-end md:items-center justify-center p-0 md:p-4 animate-in fade-in duration-200">
                    <div className="bg-white dark:bg-neutral-950 rounded-t-3xl md:rounded-2xl w-full md:w-full md:max-w-lg p-6 space-y-4 max-h-[90vh] overflow-y-auto pb-[max(1.75rem,env(safe-area-inset-bottom))] shadow-2xl">
                        <h2 className="text-lg font-bold text-gray-900 dark:text-white">Report this product</h2>

                        <div>
                            <label className="block text-sm font-semibold text-gray-700 dark:text-neutral-200 mb-2">
                                What is the problem?
                            </label>
                            <select
                                value={reportReason}
                                onChange={(e) => setReportReason(e.target.value)}
                                className="w-full px-4 py-2.5 rounded-xl border border-gray-300 dark:border-neutral-800 dark:bg-neutral-900 dark:text-white focus:outline-none focus:border-orange-500 text-sm font-semibold"
                            >
                                <option value="">Select a reason...</option>
                                <option value="Demanding advance deposit or transport fee before delivery">Demanding advance deposit / transport fee</option>
                                <option value="Asking for M-Pesa PIN, OTP, or password">Asking for M-Pesa PIN, OTP, or password</option>
                                <option value="Suspected fraud or scam product">Suspected fraud or scam</option>
                                <option value="Fake product, counterfeit item, or unavailable listing">Fake product or counterfeit item</option>
                                <option value="Incorrect product information or misleading price">Incorrect information or misleading price</option>
                                <option value="Duplicate or spam listing">Duplicate or spam listing</option>
                                <option value="Offensive or prohibited item">Offensive or prohibited item</option>
                                <option value="Other policy violation">Other policy violation</option>
                            </select>
                        </div>

                        <div>
                            <label className="block text-sm font-semibold text-gray-700 dark:text-neutral-200 mb-2">
                                Additional details (optional)
                            </label>
                            <textarea
                                value={reportDescription}
                                onChange={(e) => setReportDescription(e.target.value)}
                                placeholder="Please provide more information..."
                                className="w-full px-4 py-2 rounded-lg border border-gray-300 dark:border-neutral-800 dark:bg-neutral-900 dark:text-white focus:outline-none focus:border-orange-500 resize-none"
                                rows={4}
                            />
                        </div>

                        <div className="flex gap-3 pt-4">
                            <button
                                onClick={() => {
                                    setShowReportModal(false);
                                    setReportReason('');
                                    setReportDescription('');
                                }}
                                className="flex-1 px-4 py-2 rounded-lg border border-gray-300 dark:border-neutral-800 text-gray-700 dark:text-neutral-200 font-semibold hover:bg-gray-50 dark:hover:bg-neutral-900 transition-all"
                            >
                                Cancel
                            </button>
                            <button
                                onClick={handleSubmitReport}
                                disabled={!reportReason}
                                className="flex-1 px-4 py-2 rounded-lg bg-orange-500 hover:bg-orange-600 disabled:bg-gray-300 text-white font-semibold transition-all"
                            >
                                Submit Report
                            </button>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}
