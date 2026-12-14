"use client";

import React, { useEffect, useState } from 'react';
import { useAuthStore } from '@/store/useAuth';
import { useAuthModal } from '@/store/useAuthModal';
import { ListingWizard } from '@/components/features/ListingWizard';
import { ArrowLeft, Loader2, ShieldCheck, Store } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import api from '@/services/api';
import { canUserSell } from '@/lib/sellerAccess';

export default function PostAdPage() {
    const { isAuthenticated, isHydrated, user } = useAuthStore();
    const openAuthModal = useAuthModal((s) => s.open);
    const navigate = useNavigate();
    const [checkingSeller, setCheckingSeller] = useState(false);
    const [isSeller, setIsSeller] = useState<boolean>(() => canUserSell(user));

    useEffect(() => {
        if (!isHydrated || !isAuthenticated || !user?.id) {
            setIsSeller(false);
            setCheckingSeller(false);
            return;
        }
        if (canUserSell(user)) {
            setIsSeller(true);
            setCheckingSeller(false);
            return;
        }

        let active = true;
        setCheckingSeller(true);
        Promise.allSettled([
            api.get('/users/me'),
            api.get(`/sellers/${user.id}/is-seller`),
        ])
            .then(([meRes, sellerRes]) => {
                if (!active) return;
                const meUser = meRes.status === 'fulfilled' ? meRes.value.data : null;
                const sellerOk = sellerRes.status === 'fulfilled' && sellerRes.value.data?.is_seller === true;
                setIsSeller(meUser ? canUserSell(meUser) : (canUserSell(user) || sellerOk));
            })
            .catch(() => {
                if (active) setIsSeller(false);
            })
            .finally(() => {
                if (active) setCheckingSeller(false);
            });

        return () => {
            active = false;
        };
    }, [isHydrated, isAuthenticated, user]);

    if (isHydrated && !isAuthenticated) {
        return (
            <div className="mx-auto w-full max-w-6xl px-4 py-16 sm:px-6 lg:px-8 text-center space-y-4">
                <p className="font-bold text-gray-500">Sign in to post an ad.</p>
                <button
                    onClick={() => openAuthModal('signin')}
                    className="text-primary font-black hover:underline cursor-pointer"
                >
                    Sign In
                </button>
            </div>
        );
    }

    if (checkingSeller) {
        return (
            <div className="mx-auto w-full max-w-6xl px-4 py-20 flex flex-col items-center justify-center gap-3">
                <Loader2 className="w-8 h-8 animate-spin text-orange-500" />
                <p className="text-sm font-semibold text-gray-500 dark:text-neutral-400">
                    Checking seller verification...
                </p>
            </div>
        );
    }

    if (!isSeller) {
        return (
            <div className="mx-auto w-full max-w-xl px-4 py-12 sm:py-16">
                <button
                    onClick={() => navigate(-1)}
                    className="w-10 h-10 rounded-full border border-slate-200 dark:border-neutral-800 flex items-center justify-center text-slate-700 dark:text-neutral-200 hover:bg-slate-50 dark:hover:bg-neutral-900 transition-colors mb-6 shadow-xs"
                    aria-label="Back"
                >
                    <ArrowLeft size={18} />
                </button>

                <div className="rounded-3xl border border-orange-200 dark:border-orange-900/50 bg-white dark:bg-neutral-950 p-6 sm:p-8 shadow-lg text-center space-y-5">
                    <div className="w-14 h-14 rounded-2xl bg-orange-50 dark:bg-orange-950/40 text-orange-600 dark:text-orange-400 flex items-center justify-center mx-auto">
                        <ShieldCheck className="w-7 h-7" />
                    </div>

                    <div className="space-y-2">
                        <h1 className="text-xl sm:text-2xl font-black text-gray-900 dark:text-white">
                            Complete Your Verification to Sell
                        </h1>
                        <p className="text-sm text-gray-600 dark:text-neutral-300 leading-relaxed">
                            Your account verification is currently pending. Please complete your verification process before accessing the Seller Dashboard or posting products on Suqafuran.
                        </p>
                    </div>

                    <div className="flex flex-col sm:flex-row gap-3 pt-2">
                        <button
                            type="button"
                            onClick={() => navigate('/account?tab=verification')}
                            className="flex-1 inline-flex items-center justify-center gap-2 px-5 py-3 rounded-xl bg-orange-500 hover:bg-orange-600 text-white font-bold text-sm shadow-md shadow-orange-500/20 transition-colors"
                        >
                            <ShieldCheck className="w-4 h-4" />
                            Complete Verification
                        </button>
                        <button
                            type="button"
                            onClick={() => navigate('/shops')}
                            className="flex-1 inline-flex items-center justify-center gap-2 px-5 py-3 rounded-xl border border-slate-200 dark:border-neutral-800 text-gray-700 dark:text-neutral-200 hover:bg-slate-50 dark:hover:bg-neutral-900 font-bold text-sm transition-colors"
                        >
                            <Store className="w-4 h-4" />
                            Browse Marketplace
                        </button>
                    </div>
                </div>
            </div>
        );
    }

    return (
        <div className="mx-auto w-full max-w-[1440px] px-4 py-4 sm:px-6 lg:px-8 sm:py-8">
            <button
                onClick={() => navigate(-1)}
                className="w-10 h-10 rounded-full border border-slate-200 dark:border-neutral-800 flex items-center justify-center text-slate-700 dark:text-neutral-200 hover:bg-slate-50 dark:hover:bg-neutral-900 transition-colors mb-4 shadow-xs"
                aria-label="Back"
            >
                <ArrowLeft size={18} />
            </button>
            <ListingWizard />
        </div>
    );
}
