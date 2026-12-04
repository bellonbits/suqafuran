"use client";

import React, { useEffect, useState } from 'react';
import {
    Plus, Edit2, Trash2, Loader, X, Image as ImageIcon,
    PlayCircle, PauseCircle, Eye, MousePointerClick, RotateCcw,
} from 'lucide-react';
import api from '@/services/api';
import { advertisingService, HomepageBannerDetail, CreateBannerPayload } from '@/services/advertising';
import { DashboardLayout } from '@/components/DashboardLayout';
import { ADMIN_NAV_ITEMS } from '@/admin-dashboard/navigation';

interface ShopOption {
    id: number;
    business_name: string;
    full_name: string;
}

const CTA_PRESETS = [
    { label: 'Shop', placeholder: '/shop/rahmoshop' },
    { label: 'Category', placeholder: '/electronics' },
    { label: 'Search', placeholder: '/search?q=phones' },
    { label: 'Promotion Page', placeholder: '/safe-trading-tips' },
    { label: 'External URL', placeholder: 'https://example.com' },
    { label: 'Custom', placeholder: '/' },
];

const STATUS_STYLES: Record<string, string> = {
    draft: 'bg-slate-100 dark:bg-neutral-900 text-gray-700',
    scheduled: 'bg-blue-50 dark:bg-blue-950/30 text-blue-700',
    active: 'bg-emerald-50 dark:bg-emerald-950/30 text-green-700',
    expired: 'bg-rose-50 dark:bg-rose-950/30 text-red-700',
    paused: 'bg-amber-50 dark:bg-amber-950/30 text-amber-700',
};

function toDatetimeLocal(iso?: string): string {
    if (!iso) return '';
    const d = new Date(iso);
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

const emptyForm = () => ({
    seller_id: '1',
    title: '',
    subtitle: '',
    image_url: '',
    mobile_image_url: '',
    button_text: 'Shop Now',
    button_link: '',
    priority: 80,
    placement: 'all' as 'hero' | 'sponsored' | 'all',
    start_date: toDatetimeLocal(new Date().toISOString()),
    end_date: toDatetimeLocal(new Date(Date.now() + 30 * 24 * 60 * 60 * 1000).toISOString()),
});

const PROMO_TEMPLATES = [
    { title: 'Super Deals & Discounts', subtitle: 'Exclusive discounts up to 50% off today', button_text: 'Shop Deals', button_link: '/search?discount=true' },
    { title: 'Flash Deals Eastleigh', subtitle: 'Limited-time best prices on verified products', button_text: 'Explore Deals', button_link: '/shops' },
    { title: 'Fashion & Beauty Fest', subtitle: 'Trending styles & essentials delivered to you', button_text: 'Shop Collection', button_link: '/fashion' },
];

export default function AdminHomepageBannersPage() {
    const [banners, setBanners] = useState<HomepageBannerDetail[]>([]);
    const [shops, setShops] = useState<ShopOption[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');

    const [modalOpen, setModalOpen] = useState(false);
    const [editingId, setEditingId] = useState<number | null>(null);
    const [form, setForm] = useState(emptyForm());
    const [ctaType, setCtaType] = useState(CTA_PRESETS[0].label);
    const [uploadingDesktop, setUploadingDesktop] = useState(false);
    const [uploadingMobile, setUploadingMobile] = useState(false);
    const [saving, setSaving] = useState(false);
    const [formError, setFormError] = useState('');

    const syncCustomBannersToLocalStorage = async () => {
        try {
            const active = await advertisingService.getActiveBanners();
            if (Array.isArray(active)) {
                localStorage.setItem('suqafuran_custom_banners', JSON.stringify(active));
                const heroOnly = active.filter((b) => b.placement === 'hero' || b.placement === 'all');
                const finalHero = heroOnly.length > 0 ? heroOnly : active;
                localStorage.setItem('suqafuran_hero_banners', JSON.stringify(finalHero));
                window.dispatchEvent(new Event('suqafuran_banners_updated'));
            }
        } catch (e) {
            console.error('Failed to sync active banners', e);
        }
    };

    const navItems = ADMIN_NAV_ITEMS.map(item => ({
        ...item,
        icon: <item.icon className="w-5 h-5" />
    }));

    useEffect(() => {
        loadBanners();
        loadShops();
    }, []);

    const loadBanners = async () => {
        try {
            setLoading(true);
            const data = await advertisingService.listBanners();
            setBanners(data);
            await syncCustomBannersToLocalStorage();
        } catch (err) {
            console.error('Failed to load banners:', err);
            setError('Failed to load banners');
        } finally {
            setLoading(false);
        }
    };

    const loadShops = async () => {
        try {
            const response = await api.get('/admin/shops', { params: { limit: 500 } });
            const data = Array.isArray(response.data) ? response.data : response.data?.data || [];
            // Deduplicate shops by id to prevent duplicate keys in select dropdowns
            const seen = new Set();
            const uniqueShops = data.filter((item: ShopOption) => {
                if (!item || !item.id || seen.has(item.id)) return false;
                seen.add(item.id);
                return true;
            });
            setShops(uniqueShops);
        } catch (err) {
            console.error('Failed to load shops:', err);
        }
    };

    const openCreateModal = () => {
        setEditingId(null);
        setForm(emptyForm());
        setCtaType(CTA_PRESETS[0].label);
        setFormError('');
        setModalOpen(true);
    };

    const openEditModal = (banner: HomepageBannerDetail) => {
        setEditingId(banner.id);
        setForm({
            seller_id: String(banner.seller_id),
            title: banner.title,
            subtitle: banner.subtitle || '',
            image_url: banner.image_url,
            mobile_image_url: banner.mobile_image_url || '',
            button_text: banner.button_text,
            button_link: banner.button_link,
            priority: banner.priority,
            placement: (banner.placement || 'sponsored') as 'hero' | 'sponsored' | 'all',
            start_date: toDatetimeLocal(banner.start_date),
            end_date: toDatetimeLocal(banner.end_date),
        });
        setCtaType(CTA_PRESETS[0].label);
        setFormError('');
        setModalOpen(true);
    };

    const handleUpload = async (file: File, target: 'image_url' | 'mobile_image_url') => {
        const setUploading = target === 'image_url' ? setUploadingDesktop : setUploadingMobile;
        setUploading(true);
        try {
            const url = await advertisingService.uploadBannerImage(file);
            setForm((f) => ({ ...f, [target]: url }));
        } catch (err) {
            console.error('Upload failed:', err);
            setFormError('Image upload failed. Please try again.');
        } finally {
            setUploading(false);
        }
    };

    const handleSave = async () => {
        setFormError('');

        const effectiveSellerId = form.seller_id || (shops.length > 0 ? String(shops[0].id) : '1');
        if (!effectiveSellerId || !form.title || !form.image_url || !form.button_link || !form.start_date || !form.end_date) {
            setFormError('Please fill in title, desktop image, CTA link, and both dates.');
            return;
        }

        setSaving(true);
        try {
            if (editingId) {
                await advertisingService.updateBanner(editingId, {
                    title: form.title,
                    subtitle: form.subtitle || null,
                    image_url: form.image_url,
                    mobile_image_url: form.mobile_image_url || null,
                    button_text: form.button_text,
                    button_link: form.button_link,
                    priority: Number(form.priority),
                    placement: form.placement || 'sponsored',
                    start_date: new Date(form.start_date).toISOString(),
                    end_date: new Date(form.end_date).toISOString(),
                });
            } else {
                const payload: CreateBannerPayload = {
                    seller_id: Number(effectiveSellerId),
                    title: form.title,
                    subtitle: form.subtitle || null,
                    image_url: form.image_url,
                    mobile_image_url: form.mobile_image_url || null,
                    button_text: form.button_text,
                    button_link: form.button_link,
                    priority: Number(form.priority),
                    placement: form.placement || 'sponsored',
                    start_date: new Date(form.start_date).toISOString(),
                    end_date: new Date(form.end_date).toISOString(),
                };
                const created = await advertisingService.createBanner(payload);
                // Automatically publish the banner if dates are active now
                const now = new Date();
                const startDate = new Date(form.start_date);
                const endDate = new Date(form.end_date);
                if (startDate <= now && endDate > now && created?.id) {
                    try {
                        await advertisingService.publishBanner(created.id);
                    } catch (pubErr) {
                        console.warn('Auto-publish banner non-critical notice:', pubErr);
                    }
                }
            }
            setModalOpen(false);
            await loadBanners();
            await syncCustomBannersToLocalStorage();
        } catch (err: any) {
            setFormError(err?.response?.data?.detail || 'Failed to save banner');
        } finally {
            setSaving(false);
        }
    };

    const handlePublish = async (banner: HomepageBannerDetail) => {
        try {
            await advertisingService.publishBanner(banner.id);
            await loadBanners();
            await syncCustomBannersToLocalStorage();
        } catch (err: any) {
            alert(err?.response?.data?.detail || 'Failed to publish banner');
        }
    };

    const handlePause = async (banner: HomepageBannerDetail) => {
        try {
            await advertisingService.pauseBanner(banner.id);
            await loadBanners();
            await syncCustomBannersToLocalStorage();
        } catch (err: any) {
            alert(err?.response?.data?.detail || 'Failed to pause banner');
        }
    };

    const handleDelete = async (banner: HomepageBannerDetail) => {
        if (!confirm(`Delete banner "${banner.title}"?`)) return;
        try {
            await advertisingService.deleteBanner(banner.id);
            await loadBanners();
            await syncCustomBannersToLocalStorage();
        } catch (err: any) {
            alert(err?.response?.data?.detail || 'Failed to delete banner');
        }
    };

    const handleResetStats = async (banner: HomepageBannerDetail) => {
        if (!confirm(`Reset impressions/clicks for "${banner.title}" back to zero?`)) return;
        try {
            await advertisingService.resetBannerStats(banner.id);
            await loadBanners();
        } catch (err: any) {
            alert(err?.response?.data?.detail || 'Failed to reset stats');
        }
    };

    if (loading) {
        return (
            <DashboardLayout title="Homepage Banners" navItems={navItems} userRole="admin">
                <div className="flex items-center justify-center h-64">
                    <Loader className="w-8 h-8 animate-spin text-orange-600" />
                </div>
            </DashboardLayout>
        );
    }

    return (
        <DashboardLayout title="Homepage Banners" navItems={navItems} userRole="admin">
        <div className="p-6 max-w-7xl mx-auto">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-6">
                <div>
                    <h1 className="text-2xl font-black text-slate-900 dark:text-white">Homepage Banners & Posters</h1>
                    <p className="text-sm text-slate-400 mt-1">Manage custom promotional deal posters shown in the homepage hero carousel.</p>
                </div>
                <div className="flex items-center gap-2">
                    <a
                        href="/"
                        target="_blank"
                        rel="noreferrer"
                        className="bg-slate-100 hover:bg-slate-200 dark:bg-neutral-800 dark:hover:bg-neutral-700 text-slate-700 dark:text-neutral-200 font-semibold px-4 py-2.5 rounded-lg text-sm inline-flex items-center gap-1.5 transition-colors"
                    >
                        View Live on Homepage ↗
                    </a>
                    <button
                        onClick={openCreateModal}
                        className="bg-blue-600 hover:bg-blue-700 text-white font-semibold px-5 py-2.5 rounded-lg flex items-center gap-2 text-sm shadow-sm"
                    >
                        <Plus className="w-5 h-5" />
                        New Deal Poster
                    </button>
                </div>
            </div>

            {error && (
                <div className="mb-4 bg-red-50 text-red-600 text-sm font-semibold p-3 rounded-xl border border-red-100">
                    {error}
                </div>
            )}

            <div className="bg-white rounded-lg shadow overflow-hidden">
                <div className="overflow-x-auto">
                    <table className="w-full">
                        <thead className="bg-slate-100 dark:bg-neutral-900 border-b">
                            <tr>
                                <th className="px-6 py-3 text-left text-sm font-semibold text-slate-900 dark:text-white">Banner</th>
                                <th className="px-6 py-3 text-left text-sm font-semibold text-slate-900 dark:text-white">Placement</th>
                                <th className="px-6 py-3 text-left text-sm font-semibold text-slate-900 dark:text-white">Status</th>
                                <th className="px-6 py-3 text-left text-sm font-semibold text-slate-900 dark:text-white">Schedule</th>
                                <th className="px-6 py-3 text-left text-sm font-semibold text-slate-900 dark:text-white">Priority</th>
                                <th className="px-6 py-3 text-left text-sm font-semibold text-slate-900 dark:text-white">Performance</th>
                                <th className="px-6 py-3 text-left text-sm font-semibold text-slate-900 dark:text-white">Actions</th>
                            </tr>
                        </thead>
                        <tbody className="divide-y">
                            {banners.length === 0 ? (
                                <tr>
                                    <td colSpan={7} className="px-6 py-10 text-center text-slate-400">
                                        No banners yet — click "New Banner" to create one.
                                    </td>
                                </tr>
                            ) : (
                                banners.map((banner) => (
                                    <tr key={banner.id} className="hover:bg-slate-50 dark:bg-neutral-900/40">
                                        <td className="px-6 py-4">
                                            <div className="flex items-center gap-3">
                                                <div className="w-20 h-12 rounded-lg bg-slate-100 dark:bg-neutral-900 overflow-hidden flex items-center justify-center shrink-0">
                                                    {banner.image_url ? (
                                                        <img src={banner.image_url} alt={banner.title} className="w-full h-full object-cover" />
                                                    ) : (
                                                        <ImageIcon className="w-5 h-5 text-slate-400" />
                                                    )}
                                                </div>
                                                <div>
                                                    <p className="font-semibold text-slate-900 dark:text-white">{banner.title}</p>
                                                    <p className="text-xs text-slate-400">{banner.button_link}</p>
                                                </div>
                                            </div>
                                        </td>
                                        <td className="px-6 py-4">
                                            {banner.placement === 'hero' ? (
                                                <span className="px-2.5 py-1 rounded-full text-xs font-bold bg-purple-50 text-purple-700 dark:bg-purple-950/40 dark:text-purple-300 border border-purple-200/60 inline-flex items-center gap-1">
                                                    <span>🌟</span> Hero Ad
                                                </span>
                                            ) : banner.placement === 'all' ? (
                                                <span className="px-2.5 py-1 rounded-full text-xs font-bold bg-indigo-50 text-indigo-700 dark:bg-indigo-950/40 dark:text-indigo-300 border border-indigo-200/60 inline-flex items-center gap-1">
                                                    <span>🌐</span> Both
                                                </span>
                                            ) : (
                                                <span className="px-2.5 py-1 rounded-full text-xs font-bold bg-amber-50 text-amber-700 dark:bg-amber-950/40 dark:text-amber-300 border border-amber-200/60 inline-flex items-center gap-1">
                                                    <span>🏷️</span> Sponsored Ad
                                                </span>
                                            )}
                                        </td>
                                        <td className="px-6 py-4">
                                            <span className={`px-3 py-1 rounded-full text-xs font-medium capitalize ${STATUS_STYLES[banner.status] || 'bg-slate-100 dark:bg-neutral-900 text-gray-700'}`}>
                                                {banner.status}
                                            </span>
                                        </td>
                                        <td className="px-6 py-4 text-xs text-slate-600 dark:text-neutral-200">
                                            <div>{new Date(banner.start_date).toLocaleDateString()}</div>
                                            <div>→ {new Date(banner.end_date).toLocaleDateString()}</div>
                                        </td>
                                        <td className="px-6 py-4 text-sm text-slate-700 dark:text-neutral-200">{banner.priority}</td>
                                        <td className="px-6 py-4 text-xs text-slate-600 dark:text-neutral-200">
                                            <div className="flex items-center gap-1.5">
                                                <Eye className="w-3.5 h-3.5" /> {banner.stats?.impressions ?? 0}
                                            </div>
                                            <div className="flex items-center gap-1.5 mt-1">
                                                <MousePointerClick className="w-3.5 h-3.5" /> {banner.stats?.clicks ?? 0}
                                                {banner.stats && banner.stats.impressions > 0 && (
                                                    <span className="text-slate-400">({banner.stats.ctr.toFixed(1)}% CTR)</span>
                                                )}
                                            </div>
                                        </td>
                                        <td className="px-6 py-4">
                                            <div className="flex gap-1.5">
                                                {banner.status !== 'expired' && (
                                                    <button
                                                        onClick={() => openEditModal(banner)}
                                                        className="p-2 text-orange-600 hover:bg-orange-50 rounded"
                                                        title="Edit"
                                                    >
                                                        <Edit2 size={16} />
                                                    </button>
                                                )}
                                                {(banner.status === 'draft' || banner.status === 'scheduled' || banner.status === 'paused') && (
                                                    <button
                                                        onClick={() => handlePublish(banner)}
                                                        className="p-2 text-green-600 hover:bg-green-50 rounded"
                                                        title="Publish"
                                                    >
                                                        <PlayCircle size={16} />
                                                    </button>
                                                )}
                                                {banner.status === 'active' && (
                                                    <button
                                                        onClick={() => handlePause(banner)}
                                                        className="p-2 text-amber-600 hover:bg-amber-50 rounded"
                                                        title="Pause"
                                                    >
                                                        <PauseCircle size={16} />
                                                    </button>
                                                )}
                                                {banner.status !== 'active' && (
                                                    <button
                                                        onClick={() => handleDelete(banner)}
                                                        className="p-2 text-red-600 hover:bg-red-50 rounded"
                                                        title="Delete"
                                                    >
                                                        <Trash2 size={16} />
                                                    </button>
                                                )}
                                                {((banner.stats?.impressions ?? 0) > 0 || (banner.stats?.clicks ?? 0) > 0) && (
                                                    <button
                                                        onClick={() => handleResetStats(banner)}
                                                        className="p-2 text-slate-400 hover:bg-slate-100 dark:bg-neutral-900 rounded"
                                                        title="Reset impressions/clicks to zero (e.g. after test traffic)"
                                                    >
                                                        <RotateCcw size={16} />
                                                    </button>
                                                )}
                                            </div>
                                        </td>
                                    </tr>
                                ))
                            )}
                        </tbody>
                    </table>
                </div>
            </div>

            {modalOpen && (
                <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/50 p-4" onClick={() => setModalOpen(false)}>
                    <div
                        onClick={(e) => e.stopPropagation()}
                        className="w-full max-w-2xl max-h-[90vh] overflow-y-auto bg-white rounded-2xl shadow-2xl p-6 space-y-4"
                    >
                        <div className="flex items-center justify-between">
                            <h2 className="text-lg font-black text-slate-900 dark:text-white">
                                {editingId ? 'Edit Banner' : 'New Banner'}
                            </h2>
                            <button onClick={() => setModalOpen(false)} className="text-slate-400 hover:text-slate-700 dark:text-neutral-200">
                                <X className="w-5 h-5" />
                            </button>
                        </div>

                        {formError && (
                            <div className="bg-red-50 text-red-600 text-xs font-bold p-3 rounded-lg">{formError}</div>
                        )}

                        {!editingId && (
                            <div className="bg-blue-50/60 dark:bg-blue-950/20 border border-blue-100 dark:border-blue-900/40 p-3 rounded-xl">
                                <p className="text-[11px] font-bold uppercase tracking-wider text-blue-700 dark:text-blue-400 mb-2">
                                    Quick Deal Templates:
                                </p>
                                <div className="flex flex-wrap gap-1.5">
                                    {PROMO_TEMPLATES.map((tmpl) => (
                                        <button
                                            key={tmpl.title}
                                            type="button"
                                            onClick={() => setForm((f) => ({
                                                ...f,
                                                title: tmpl.title,
                                                subtitle: tmpl.subtitle,
                                                button_text: tmpl.button_text,
                                                button_link: tmpl.button_link,
                                            }))}
                                            className="text-xs bg-white dark:bg-neutral-800 border border-blue-200 dark:border-neutral-700 hover:border-blue-400 text-slate-800 dark:text-neutral-200 px-2.5 py-1 rounded-lg transition-colors text-left"
                                        >
                                            {tmpl.title}
                                        </button>
                                    ))}
                                </div>
                            </div>
                        )}

                        <div>
                            <label className="text-xs font-bold text-slate-600 dark:text-neutral-200 block mb-1">
                                Shop / Promotion Sponsor
                            </label>
                            <select
                                value={form.seller_id}
                                onChange={(e) => setForm((f) => ({ ...f, seller_id: e.target.value }))}
                                disabled={!!editingId}
                                className="w-full rounded-xl border border-slate-200 dark:border-neutral-800 px-3 py-2.5 text-sm disabled:bg-slate-50 dark:bg-neutral-900/40 disabled:text-slate-400"
                            >
                                <option value="1">✨ Suqafuran Official / Platform Deals</option>
                                {shops.map((shop, idx) => (
                                    <option key={`shop-${shop.id}-${idx}`} value={shop.id}>
                                        {shop.business_name} ({shop.full_name})
                                    </option>
                                ))}
                            </select>
                        </div>

                        <div className="grid grid-cols-2 gap-3">
                            <div>
                                <label className="text-xs font-bold text-slate-600 dark:text-neutral-200 block mb-1">Title</label>
                                <input
                                    type="text"
                                    value={form.title}
                                    onChange={(e) => setForm((f) => ({ ...f, title: e.target.value }))}
                                    placeholder="Back to School Sale"
                                    className="w-full rounded-xl border border-slate-200 dark:border-neutral-800 px-3 py-2.5 text-sm"
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-slate-600 dark:text-neutral-200 block mb-1">Subtitle</label>
                                <input
                                    type="text"
                                    value={form.subtitle}
                                    onChange={(e) => setForm((f) => ({ ...f, subtitle: e.target.value }))}
                                    placeholder="Up to 50% off electronics"
                                    className="w-full rounded-xl border border-slate-200 dark:border-neutral-800 px-3 py-2.5 text-sm"
                                />
                            </div>
                        </div>

                        <div className="grid grid-cols-2 gap-3">
                            <div>
                                <label className="text-xs font-bold text-slate-600 dark:text-neutral-200 block mb-1">
                                    Hero Poster Image (Full Background)
                                </label>
                                <p className="text-[11px] text-slate-400 mb-1.5">
                                    Recommended: <strong>1600 × 900 px (16:9)</strong>. Keep text & logos within inner 80% safe zone.
                                </p>
                                <input
                                    type="file"
                                    accept="image/*"
                                    onChange={(e) => e.target.files?.[0] && handleUpload(e.target.files[0], 'image_url')}
                                    className="w-full text-xs"
                                />
                                {uploadingDesktop && <p className="text-xs text-slate-400 mt-1">Uploading...</p>}
                                {form.image_url && (
                                    <img src={form.image_url} alt="" className="mt-2 w-full h-20 object-cover rounded-lg" />
                                )}
                            </div>
                            <div>
                                <label className="text-xs font-bold text-slate-600 dark:text-neutral-200 block mb-1">
                                    Mobile Poster Image (Optional)
                                </label>
                                <p className="text-[11px] text-slate-400 mb-1.5">
                                    Recommended: <strong>800 × 450 px</strong> (or 800 × 500 px).
                                </p>
                                <input
                                    type="file"
                                    accept="image/*"
                                    onChange={(e) => e.target.files?.[0] && handleUpload(e.target.files[0], 'mobile_image_url')}
                                    className="w-full text-xs"
                                />
                                {uploadingMobile && <p className="text-xs text-slate-400 mt-1">Uploading...</p>}
                                {form.mobile_image_url && (
                                    <img src={form.mobile_image_url} alt="" className="mt-2 w-full h-20 object-cover rounded-lg" />
                                )}
                            </div>
                        </div>

                        <div>
                            <label className="text-xs font-bold text-slate-600 dark:text-neutral-200 block mb-1">Ad Placement</label>
                            <select
                                value={form.placement || 'sponsored'}
                                onChange={(e) => setForm((f) => ({ ...f, placement: e.target.value as any }))}
                                className="w-full rounded-xl border border-slate-200 dark:border-neutral-800 px-3 py-2.5 text-sm mb-1 bg-white dark:bg-neutral-900"
                            >
                                <option value="sponsored">🏷️ Sponsored Ads (Homepage Cards)</option>
                                <option value="hero">🌟 Main Hero Ad (Top Banner Carousel)</option>
                                <option value="all">🌐 Both (Hero & Sponsored Cards)</option>
                            </select>
                            <p className="text-[11px] text-slate-400">
                                Choose whether this ad appears in the Sponsored Deals card strip, as the primary Hero slide, or both.
                            </p>
                        </div>

                        <div>
                            <label className="text-xs font-bold text-slate-600 dark:text-neutral-200 block mb-1">CTA Link Type</label>
                            <select
                                value={ctaType}
                                onChange={(e) => setCtaType(e.target.value)}
                                className="w-full rounded-xl border border-slate-200 dark:border-neutral-800 px-3 py-2.5 text-sm mb-2"
                            >
                                {CTA_PRESETS.map((preset) => (
                                    <option key={preset.label} value={preset.label}>{preset.label}</option>
                                ))}
                            </select>
                            <div className="grid grid-cols-2 gap-3">
                                <input
                                    type="text"
                                    value={form.button_link}
                                    onChange={(e) => setForm((f) => ({ ...f, button_link: e.target.value }))}
                                    placeholder={CTA_PRESETS.find((p) => p.label === ctaType)?.placeholder}
                                    className="w-full rounded-xl border border-slate-200 dark:border-neutral-800 px-3 py-2.5 text-sm"
                                />
                                <input
                                    type="text"
                                    value={form.button_text}
                                    onChange={(e) => setForm((f) => ({ ...f, button_text: e.target.value }))}
                                    placeholder="Shop Now"
                                    className="w-full rounded-xl border border-slate-200 dark:border-neutral-800 px-3 py-2.5 text-sm"
                                />
                            </div>
                        </div>

                        <div className="grid grid-cols-3 gap-3">
                            <div>
                                <label className="text-xs font-bold text-slate-600 dark:text-neutral-200 block mb-1">Priority</label>
                                <input
                                    type="number"
                                    min={1}
                                    max={100}
                                    value={form.priority}
                                    onChange={(e) => setForm((f) => ({ ...f, priority: Number(e.target.value) }))}
                                    className="w-full rounded-xl border border-slate-200 dark:border-neutral-800 px-3 py-2.5 text-sm"
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-slate-600 dark:text-neutral-200 block mb-1">Start Date</label>
                                <input
                                    type="datetime-local"
                                    value={form.start_date}
                                    onChange={(e) => setForm((f) => ({ ...f, start_date: e.target.value }))}
                                    className="w-full rounded-xl border border-slate-200 dark:border-neutral-800 px-3 py-2.5 text-sm"
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-slate-600 dark:text-neutral-200 block mb-1">End Date</label>
                                <input
                                    type="datetime-local"
                                    value={form.end_date}
                                    onChange={(e) => setForm((f) => ({ ...f, end_date: e.target.value }))}
                                    className="w-full rounded-xl border border-slate-200 dark:border-neutral-800 px-3 py-2.5 text-sm"
                                />
                            </div>
                        </div>

                        <button
                            onClick={handleSave}
                            disabled={saving || uploadingDesktop || uploadingMobile}
                            className="w-full bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white font-bold py-3 rounded-lg mt-2"
                        >
                            {saving ? 'Saving...' : editingId ? 'Save Changes' : 'Create Banner (Draft)'}
                        </button>
                        {!editingId && (
                            <p className="text-xs text-slate-400 text-center">
                                Banners are created as drafts — publish from the list once ready.
                            </p>
                        )}
                    </div>
                </div>
            )}
        </div>
        </DashboardLayout>
    );
}
