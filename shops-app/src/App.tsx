import { useEffect, useState, lazy, Suspense } from 'react'
import { Routes, Route, useLocation, Navigate, useNavigate } from 'react-router-dom'
import { isCapacitorApp } from './lib/capacitor-utils'
import { configureStatusBar } from './lib/status-bar'
import { pushNotificationsService } from './services/push-notifications'
import { useDeepLinks } from './hooks/useDeepLinks'
import { Header } from './components/shared/Header'
import { trackPageView, initConsentModeListener, captureAcquisitionChannel } from './lib/analytics'
import { visitorIntelligence } from './lib/visitorIntelligence'
import ProtectedRoute from './components/ProtectedRoute'
import { SellerLayout } from './components/SellerLayout'
import HomePage from './pages/HomePage'

const Onboarding = lazy(() => import('./components/Onboarding'))
const Footer = lazy(() => import('./components/shared/Footer').then((m) => ({ default: m.Footer })))
const AuthModal = lazy(() => import('./components/shared/AuthModal').then((m) => ({ default: m.AuthModal })))
const AISupportChat = lazy(() => import('./components/shared/AISupportChat').then((m) => ({ default: m.AISupportChat })))
const CookieConsentBanner = lazy(() => import('./components/shared/CookieConsentBanner').then((m) => ({ default: m.CookieConsentBanner })))
const MobileAppPrompt = lazy(() => import('./components/shared/MobileAppPrompt').then((m) => ({ default: m.MobileAppPrompt })))
const ShopsPage = lazy(() => import('./pages/ShopsPage'))
const ShopDetailPage = lazy(() => import('./pages/ShopDetailPage'))
const CategoryPage = lazy(() => import('./pages/CategoryPage'))
const SearchPage = lazy(() => import('./pages/SearchPage'))
const ListingDetailPage = lazy(() => import('./pages/ListingDetailPage'))
const AiShopperPage = lazy(() => import('./pages/AiShopperPage'))
const CartPage = lazy(() => import('./pages/CartPage'))
const LoginPage = lazy(() => import('./pages/LoginPage'))
const SignupPage = lazy(() => import('./pages/SignupPage'))
const AuthCallbackPage = lazy(() => import('./pages/AuthCallbackPage'))
const ResetPasswordPage = lazy(() => import('./pages/ResetPasswordPage'))
const AccountPage = lazy(() => import('./pages/AccountPage'))
const SettingsPage = lazy(() => import('./pages/SettingsPage'))
const NotificationSettingsPage = lazy(() => import('./pages/NotificationSettingsPage'))
const SecurityLogsPage = lazy(() => import('./pages/SecurityLogsPage'))
const MessagesPage = lazy(() => import('./pages/MessagesPage'))
const OrdersPage = lazy(() => import('./pages/OrdersPage'))
const FavoritesPage = lazy(() => import('./pages/FavoritesPage'))
const SavedSearchesPage = lazy(() => import('./pages/SavedSearchesPage'))
const PriceAlertsPage = lazy(() => import('./pages/PriceAlertsPage'))
const FollowingPage = lazy(() => import('./pages/FollowingPage'))
const PostAdPage = lazy(() => import('./pages/PostAdPage'))
const SellerDashboardPage = lazy(() => import('./pages/SellerDashboardPage'))
const SellerShopPage = lazy(() => import('./pages/SellerShopPage'))
const SellerProductsPage = lazy(() => import('./pages/SellerProductsPage'))
const SellerBulkImportPage = lazy(() => import('./pages/SellerBulkImportPage'))
const SellerOrdersPage = lazy(() => import('./pages/SellerOrdersPage'))
const SellerMessagesPage = lazy(() => import('./pages/SellerMessagesPage'))
const SellerCustomersPage = lazy(() => import('./pages/SellerCustomersPage'))
const SellerFinancePage = lazy(() => import('./pages/SellerFinancePage'))
const SellerAnalyticsPage = lazy(() => import('./pages/SellerAnalyticsPage'))
const SellerInventoryPage = lazy(() => import('./pages/SellerInventoryPage'))
const SellerMarketingPage = lazy(() => import('./pages/SellerMarketingPage'))
const SellerFeaturedAdsPage = lazy(() => import('./pages/SellerFeaturedAdsPage'))
const SellerReviewsPage = lazy(() => import('./pages/SellerReviewsPage'))
const SellerVerificationPage = lazy(() => import('./pages/SellerVerificationPage'))
const SellerSettingsPage = lazy(() => import('./pages/SellerSettingsPage'))
const SellerStaffPage = lazy(() => import('./pages/SellerStaffPage'))
const SellerSubscriptionPage = lazy(() => import('./pages/SellerSubscriptionPage'))
const SellerReportsPage = lazy(() => import('./pages/SellerReportsPage'))
const AdminDashboardMainPage = lazy(() => import('./pages/AdminDashboardMainPage'))
const AdminListingsPage = lazy(() => import('./pages/AdminListingsPage'))
const AdminSellersPage = lazy(() => import('./pages/AdminSellersPage'))
const AdminShopsPage = lazy(() => import('./pages/AdminShopsPage'))
const AdminUsersPage = lazy(() => import('./pages/AdminUsersPage'))
const AdminCategoriesPage = lazy(() => import('./pages/AdminCategoriesPage'))
const AdminOrdersPage = lazy(() => import('./pages/AdminOrdersPage'))
const AdminDisputesPage = lazy(() => import('./pages/AdminDisputesPage'))
const AdminConversationsPage = lazy(() => import('./pages/AdminConversationsPage'))
const AdminFraudPage = lazy(() => import('./pages/AdminFraudPage'))
const AdminReportsPage = lazy(() => import('./pages/AdminReportsPage'))
const AdminAttributionPage = lazy(() => import('./pages/AdminAttributionPage'))
const AdminSupportPage = lazy(() => import('./pages/AdminSupportPage'))
const AdminVerificationsPage = lazy(() => import('./pages/AdminVerificationsPage'))
const AdminUnusualAccountsPage = lazy(() => import('./pages/AdminUnusualAccountsPage'))
const AdminAnalyticsPage = lazy(() => import('./pages/AdminAnalyticsPage'))
const AdminAnalyticsMainPage = lazy(() => import('./pages/AdminAnalyticsMainPage'))
const AdminAnalyticsHubPage = lazy(() => import('./pages/AdminAnalyticsHubPage'))
const AdminAnalyticsOverviewPage = lazy(() => import('./pages/AdminAnalyticsOverviewPage'))
const AdminAnalyticsBuyersPage = lazy(() => import('./pages/AdminAnalyticsBuyersPage'))
const AdminAnalyticsPlatformPage = lazy(() => import('./pages/AdminAnalyticsPlatformPage'))
const AdminAnalyticsAssistantPage = lazy(() => import('./pages/AdminAnalyticsAssistantPage'))
const AdminAnalyticsAccessPage = lazy(() => import('./pages/AdminAnalyticsAccessPage'))
const AdminAnalyticsUsersPage = lazy(() => import('./pages/AdminAnalyticsUsersPage'))
const AdminAnalyticsSellersPage = lazy(() => import('./pages/AdminAnalyticsSellersPage'))
const AdminAnalyticsDevicesPage = lazy(() => import('./pages/AdminAnalyticsDevicesPage'))
const AdminAnalyticsGeographicPage = lazy(() => import('./pages/AdminAnalyticsGeographicPage'))
const AdminAnalyticsCommunicationPage = lazy(() => import('./pages/AdminAnalyticsCommunicationPage'))
const AdminAnalyticsAlertsPage = lazy(() => import('./pages/AdminAnalyticsAlertsPage'))
const AdminAnalyticsGA4Page = lazy(() => import('./pages/AdminAnalyticsGA4Page'))
const AdminBulkProductsPage = lazy(() => import('./pages/AdminBulkProductsPage'))
const AdminHomepageBannersPage = lazy(() => import('./pages/AdminHomepageBannersPage'))
const AdminCustomerSegmentsPage = lazy(() => import('./pages/AdminCustomerSegmentsPage'))
const AdminEmailAnalyticsPage = lazy(() => import('./pages/AdminEmailAnalyticsPage'))
const AdminEmailTemplatesPage = lazy(() => import('./pages/AdminEmailTemplatesPage'))
const AdminFeaturedAdsPage = lazy(() => import('./pages/AdminFeaturedAdsPage'))
const AdminSubscriptionsPage = lazy(() => import('./pages/AdminSubscriptionsPage'))
const AdminRevenueDashboardPage = lazy(() => import('./pages/AdminRevenueDashboardPage'))
const AdminSystemMessagesPage = lazy(() => import('./pages/AdminSystemMessagesPage'))
const AdminUserLifecyclePage = lazy(() => import('./pages/AdminUserLifecyclePage'))
const AdminMonitoringAlertsPage = lazy(() => import('./pages/AdminMonitoringAlertsPage'))
const AdminMonitoringKafkaPage = lazy(() => import('./pages/AdminMonitoringKafkaPage'))
const AdminMonitoringLivePage = lazy(() => import('./pages/AdminMonitoringLivePage'))
const AdminMonitoringNotificationsPage = lazy(() => import('./pages/AdminMonitoringNotificationsPage'))
const AdminMonitoringTracesPage = lazy(() => import('./pages/AdminMonitoringTracesPage'))
const AdminShopsAltPage = lazy(() => import('./pages/AdminShopsAltPage'))
const AdminMonitoringAlertsAltPage = lazy(() => import('./pages/AdminMonitoringAlertsAltPage'))
const AdminMonitoringKafkaAltPage = lazy(() => import('./pages/AdminMonitoringKafkaAltPage'))
const AdminMonitoringLiveAltPage = lazy(() => import('./pages/AdminMonitoringLiveAltPage'))
const AdminMonitoringNotificationsAltPage = lazy(() => import('./pages/AdminMonitoringNotificationsAltPage'))
const AdminMonitoringTracesAltPage = lazy(() => import('./pages/AdminMonitoringTracesAltPage'))
const AgentDashboardPage = lazy(() => import('./pages/AgentDashboardPage'))
const AgentEarningsPage = lazy(() => import('./pages/AgentEarningsPage'))
const AgentAnalyticsPage = lazy(() => import('./pages/AgentAnalyticsPage'))
const AgentInquiriesPage = lazy(() => import('./pages/AgentInquiriesPage'))
const AgentListingsPage = lazy(() => import('./pages/AgentListingsPage'))
const AgentShopsPage = lazy(() => import('./pages/AgentShopsPage'))
const HelpCenterPage = lazy(() => import('./pages/HelpCenterPage'))
const SafeTradingTipsPage = lazy(() => import('./pages/SafeTradingTipsPage'))
const TermsOfUsePage = lazy(() => import('./pages/TermsOfUsePage'))
const ReturnPolicyPage = lazy(() => import('./pages/ReturnPolicyPage'))

const AdminDashboardPagePlaceholder = () => (
  <div className="w-full">
    <div className="px-4 py-8">
      <h1 className="text-3xl font-bold mb-4">Admin Dashboard</h1>
      <p className="text-gray-600">Loading admin dashboard...</p>
    </div>
  </div>
)

// Non-intrusive top indicator while a lazy chunk loads, without blocking or flashing full-page loading screens
const RouteLoadingFallback = () => (
  <div className="fixed top-0 left-0 right-0 h-0.5 bg-gradient-to-r from-sky-400 via-indigo-500 to-sky-400 animate-pulse z-[9999]" />
)

function AppLayout({ children }: { children: React.ReactNode }) {
  const { pathname } = useLocation()
  const isChatRoute = pathname.startsWith('/messages') || pathname.startsWith('/seller-dashboard/messages') || pathname.startsWith('/ai-shopper') || pathname.startsWith('/ai')

  return (
    <div className="flex flex-col min-h-screen bg-white dark:bg-black overflow-x-clip">
      <Header />
      <div style={{ height: 'calc(env(safe-area-inset-top, 0px) + 3rem)' }} className="shrink-0 w-full md:hidden" />
      <div className="shrink-0 w-full hidden md:block h-16" />

      <div className="flex flex-1 min-w-0 w-full">
        <div className="flex-1 flex flex-col min-w-0 w-full">
          <main className={isChatRoute ? "flex-1 min-w-0 flex flex-col w-full" : "flex-1 min-w-0 w-full"}>
            {children}
          </main>
          {!isChatRoute && (
            <Suspense fallback={null}>
              <Footer />
            </Suspense>
          )}
        </div>
      </div>
      <Suspense fallback={null}>
        <AuthModal />
        {!isChatRoute && <AISupportChat />}
      </Suspense>
    </div>
  )
}

// React Router doesn't reset scroll position on navigation by default (unlike
// a traditional multi-page site) -- without this, clicking through to a new
// page keeps whatever scroll offset the previous page was left at.
function ScrollToTop() {
  const { pathname } = useLocation()
  useEffect(() => {
    document.body.style.overflow = ''
    document.documentElement.style.overflow = ''
    window.scrollTo(0, 0)
  }, [pathname])
  return null
}

function AnalyticsTracker() {
  const location = useLocation()

  // Initialize consent mode listener, acquisition channel, and Visitor Intelligence SDK
  useEffect(() => {
    captureAcquisitionChannel()
    visitorIntelligence.init()
    const cleanupConsent = initConsentModeListener()
    return cleanupConsent
  }, [])

  // Send GA4 page_view on every SPA route change
  useEffect(() => {
    trackPageView(location.pathname + location.search)
  }, [location.pathname, location.search])

  return null
}

export default function App() {
  const navigate = useNavigate()
  const [showOnboarding, setShowOnboarding] = useState(() => {
    if (!isCapacitorApp()) return false
    try {
      return localStorage.getItem('onboarding_seen') !== 'true'
    } catch {
      return false
    }
  })

  useEffect(() => {
    configureStatusBar()
    pushNotificationsService.initialize((path) => navigate(path))
  }, [navigate])

  useDeepLinks()

  // Route-level code splitting keeps the initial bundle small, but it means
  // the very first tap on a product/shop card -- by far the most common
  // action on the site -- has to fetch that page's JS chunk before it can
  // even start rendering, which reads as "slow to open" even though the
  // actual page is fast once loaded. Prefetch those two chunks in the
  // background once the browser is idle, well after the homepage itself has
  // painted, so by the time someone taps a card the chunk is usually already
  // cached and the navigation is instant.
  useEffect(() => {
    const prefetch = () => {
      import('./pages/ListingDetailPage')
      import('./pages/ShopDetailPage')
    }
    const idleId = (window as any).requestIdleCallback
      ? (window as any).requestIdleCallback(prefetch, { timeout: 3000 })
      : setTimeout(prefetch, 2000)
    return () => {
      if ((window as any).cancelIdleCallback) (window as any).cancelIdleCallback(idleId)
      else clearTimeout(idleId)
    }
  }, [])

  if (showOnboarding) {
    return (
      <Suspense fallback={null}>
        <Onboarding onComplete={() => setShowOnboarding(false)} />
      </Suspense>
    )
  }

  return (
    <>
    <ScrollToTop />
    <AnalyticsTracker />
    <Suspense fallback={null}>
      <CookieConsentBanner />
      <MobileAppPrompt />
    </Suspense>
    <Suspense fallback={<RouteLoadingFallback />}>
    <Routes>
      {/* Marketplace Pages */}
      <Route element={<AppLayout><HomePage /></AppLayout>} path="/" />
      <Route element={<AppLayout><ShopsPage /></AppLayout>} path="/shops" />
      <Route element={<AppLayout><ShopDetailPage /></AppLayout>} path="/shop" />
      <Route element={<AppLayout><ShopDetailPage /></AppLayout>} path="/shop/:slug" />
      <Route element={<AppLayout><SearchPage /></AppLayout>} path="/search" />
      <Route element={<AppLayout><AiShopperPage /></AppLayout>} path="/ai-shopper" />
      <Route element={<AppLayout><AiShopperPage /></AppLayout>} path="/ai" />
      <Route element={<AppLayout><ListingDetailPage /></AppLayout>} path="/listing/:id" />
      <Route element={<AppLayout><ListingDetailPage /></AppLayout>} path="/listings/:id" />
      <Route element={<AppLayout><CartPage /></AppLayout>} path="/cart" />
      <Route element={<AppLayout><CartPage /></AppLayout>} path="/checkout" />

      {/* Support & Legal Pages */}
      <Route element={<AppLayout><HelpCenterPage /></AppLayout>} path="/help-center" />
      <Route element={<AppLayout><HelpCenterPage /></AppLayout>} path="/support" />
      <Route element={<AppLayout><SafeTradingTipsPage /></AppLayout>} path="/safe-trading-tips" />
      <Route element={<AppLayout><TermsOfUsePage /></AppLayout>} path="/terms-of-use" />
      <Route element={<AppLayout><ReturnPolicyPage /></AppLayout>} path="/return-policy" />
      <Route element={<AppLayout><ReturnPolicyPage /></AppLayout>} path="/returns" />
      <Route element={<AppLayout><ReturnPolicyPage /></AppLayout>} path="/refund-policy" />

      {/* Authentication Pages */}
      <Route element={<AppLayout><LoginPage /></AppLayout>} path="/login" />
      <Route element={<AppLayout><SignupPage /></AppLayout>} path="/signup" />
      <Route element={<AppLayout><AuthCallbackPage /></AppLayout>} path="/auth/callback" />
      <Route element={<AppLayout><ResetPasswordPage /></AppLayout>} path="/reset-password" />

      {/* User Account Pages - Protected */}
      <Route element={<ProtectedRoute><AppLayout><AccountPage /></AppLayout></ProtectedRoute>} path="/account" />
      <Route path="/settings" element={<Navigate to="/account" replace />} />
      <Route element={<ProtectedRoute><AppLayout><NotificationSettingsPage /></AppLayout></ProtectedRoute>} path="/settings/notifications" />
      <Route element={<ProtectedRoute><AppLayout><SecurityLogsPage /></AppLayout></ProtectedRoute>} path="/security-logs" />
      <Route element={<ProtectedRoute><AppLayout><MessagesPage /></AppLayout></ProtectedRoute>} path="/messages" />
      <Route element={<ProtectedRoute><AppLayout><OrdersPage /></AppLayout></ProtectedRoute>} path="/orders" />
      <Route element={<ProtectedRoute><AppLayout><FavoritesPage /></AppLayout></ProtectedRoute>} path="/favorites" />
      <Route element={<ProtectedRoute><AppLayout><SavedSearchesPage /></AppLayout></ProtectedRoute>} path="/saved-searches" />
      <Route element={<ProtectedRoute><AppLayout><PriceAlertsPage /></AppLayout></ProtectedRoute>} path="/price-alerts" />
      <Route element={<ProtectedRoute><AppLayout><FollowingPage /></AppLayout></ProtectedRoute>} path="/following" />

      {/* Post Ad / Sell - Protected */}
      <Route element={<ProtectedRoute><AppLayout><PostAdPage /></AppLayout></ProtectedRoute>} path="/post-ad" />
      <Route element={<ProtectedRoute><AppLayout><PostAdPage /></AppLayout></ProtectedRoute>} path="/sell" />

      {/* Seller Dashboard Pages - Protected (Seller Role) */}
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerDashboardPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerShopPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/shop" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerProductsPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/products" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><PostAdPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/products/add" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerBulkImportPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/products/bulk-import" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerOrdersPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/orders" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerMessagesPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/messages" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerCustomersPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/customers" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerFinancePage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/finance" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerAnalyticsPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/analytics" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerInventoryPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/inventory" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerMarketingPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/marketing" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerFeaturedAdsPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/featured-ads" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerReviewsPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/reviews" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerVerificationPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/verification" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerSettingsPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/settings" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerStaffPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/settings/staff" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerSubscriptionPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/subscription" />
      <Route element={<ProtectedRoute requiredRole="seller"><SellerLayout><SellerReportsPage /></SellerLayout></ProtectedRoute>} path="/seller-dashboard/reports" />

      {/* Admin Panel - Main Pages - Protected */}
      <Route path="/admin" element={<Navigate to="/admin-dashboard" replace />} />
      <Route path="/admin/" element={<Navigate to="/admin-dashboard" replace />} />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminDashboardMainPage /></ProtectedRoute>} path="/admin-dashboard" />
      <Route element={<ProtectedRoute requiredRole="admin"><AccountPage /></ProtectedRoute>} path="/admin-dashboard/settings" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminListingsPage /></ProtectedRoute>} path="/admin-listings" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminSellersPage /></ProtectedRoute>} path="/admin-sellers" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminShopsPage /></ProtectedRoute>} path="/admin-shops" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminUsersPage /></ProtectedRoute>} path="/admin-users" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminCategoriesPage /></ProtectedRoute>} path="/admin-categories" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminOrdersPage /></ProtectedRoute>} path="/admin-orders" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminDisputesPage /></ProtectedRoute>} path="/admin-disputes" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminConversationsPage /></ProtectedRoute>} path="/admin-messages" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminFraudPage /></ProtectedRoute>} path="/admin-fraud" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminReportsPage /></ProtectedRoute>} path="/admin-reports" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminAttributionPage /></ProtectedRoute>} path="/admin-dashboard/attribution" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminSupportPage /></ProtectedRoute>} path="/admin-support" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminVerificationsPage /></ProtectedRoute>} path="/admin-verifications" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminUnusualAccountsPage /></ProtectedRoute>} path="/admin-unusual-accounts" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminAnalyticsPage /></ProtectedRoute>} path="/admin-analytics" />

      {/* Unified Admin Analytics & Intelligence Hub - Protected */}
      <Route element={<ProtectedRoute requiredRole="admin"><AdminAnalyticsHubPage /></ProtectedRoute>} path="/admin-dashboard/analytics" />
      <Route element={<ProtectedRoute requiredRole="admin"><Navigate to="/admin-dashboard/analytics?tab=overview" replace /></ProtectedRoute>} path="/admin-dashboard/analytics/overview" />
      <Route element={<ProtectedRoute requiredRole="admin"><Navigate to="/admin-dashboard/analytics?tab=buyers" replace /></ProtectedRoute>} path="/admin-dashboard/analytics/buyers" />
      <Route element={<ProtectedRoute requiredRole="admin"><Navigate to="/admin-dashboard/analytics?tab=sellers" replace /></ProtectedRoute>} path="/admin-dashboard/analytics/sellers" />
      <Route element={<ProtectedRoute requiredRole="admin"><Navigate to="/admin-dashboard/analytics?tab=platform" replace /></ProtectedRoute>} path="/admin-dashboard/analytics/platform" />
      <Route element={<ProtectedRoute requiredRole="admin"><Navigate to="/admin-dashboard/analytics?tab=ga4" replace /></ProtectedRoute>} path="/admin-dashboard/analytics/ga4" />
      <Route element={<ProtectedRoute requiredRole="admin"><Navigate to="/admin-dashboard/analytics?tab=ga4" replace /></ProtectedRoute>} path="/admin-dashboard/analytics/gtm" />
      <Route element={<ProtectedRoute requiredRole="admin"><Navigate to="/admin-dashboard/analytics?tab=assistant" replace /></ProtectedRoute>} path="/admin-dashboard/analytics/assistant" />
      <Route element={<ProtectedRoute requiredRole="admin"><Navigate to="/admin-dashboard/analytics?tab=access" replace /></ProtectedRoute>} path="/admin-dashboard/analytics/access" />

      {/* Legacy Analytics Sub-routes for backwards compatibility */}
      <Route element={<ProtectedRoute requiredRole="admin"><AdminAnalyticsUsersPage /></ProtectedRoute>} path="/admin-dashboard/analytics/users" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminAnalyticsDevicesPage /></ProtectedRoute>} path="/admin-dashboard/analytics/devices" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminAnalyticsGeographicPage /></ProtectedRoute>} path="/admin-dashboard/analytics/geographic" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminAnalyticsAlertsPage /></ProtectedRoute>} path="/admin-dashboard/analytics/alerts" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminAnalyticsCommunicationPage /></ProtectedRoute>} path="/admin-dashboard/analytics/communication" />

      {/* Admin Dashboard Features - Protected */}
      <Route element={<ProtectedRoute requiredRole="admin"><AdminHomepageBannersPage /></ProtectedRoute>} path="/admin-dashboard/marketing/banners" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminHomepageBannersPage /></ProtectedRoute>} path="/admin-banners" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminHomepageBannersPage /></ProtectedRoute>} path="/admin-homepage-banners" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminHomepageBannersPage /></ProtectedRoute>} path="/admin/banners" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminBulkProductsPage /></ProtectedRoute>} path="/admin-dashboard/bulk-products" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminCustomerSegmentsPage /></ProtectedRoute>} path="/admin-dashboard/customer-segments" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminEmailAnalyticsPage /></ProtectedRoute>} path="/admin-dashboard/email-analytics" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminEmailTemplatesPage /></ProtectedRoute>} path="/admin-dashboard/email-templates" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminFeaturedAdsPage /></ProtectedRoute>} path="/admin-dashboard/featured-ads" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminSubscriptionsPage /></ProtectedRoute>} path="/admin-dashboard/subscriptions" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminRevenueDashboardPage /></ProtectedRoute>} path="/admin-dashboard/revenue" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminRevenueDashboardPage /></ProtectedRoute>} path="/admin-revenue" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminSystemMessagesPage /></ProtectedRoute>} path="/admin-dashboard/system-messages" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminUserLifecyclePage /></ProtectedRoute>} path="/admin-dashboard/user-lifecycle" />

      {/* Admin Dashboard Monitoring - Protected */}
      <Route element={<ProtectedRoute requiredRole="admin"><AdminMonitoringAlertsPage /></ProtectedRoute>} path="/admin-dashboard/monitoring/alerts" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminMonitoringKafkaPage /></ProtectedRoute>} path="/admin-dashboard/monitoring/kafka" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminMonitoringLivePage /></ProtectedRoute>} path="/admin-dashboard/monitoring/live" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminMonitoringNotificationsPage /></ProtectedRoute>} path="/admin-dashboard/monitoring/notifications" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminMonitoringNotificationsPage /></ProtectedRoute>} path="/admin-monitoring/notifications" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminMonitoringTracesPage /></ProtectedRoute>} path="/admin-dashboard/monitoring/traces" />

      {/* Admin Alt Routes - Protected */}
      <Route element={<ProtectedRoute requiredRole="admin"><AdminShopsAltPage /></ProtectedRoute>} path="/admin/shops" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminMonitoringAlertsAltPage /></ProtectedRoute>} path="/admin/monitoring/alerts" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminMonitoringKafkaAltPage /></ProtectedRoute>} path="/admin/monitoring/kafka" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminMonitoringLiveAltPage /></ProtectedRoute>} path="/admin/monitoring/live" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminMonitoringNotificationsAltPage /></ProtectedRoute>} path="/admin/monitoring/notifications" />
      <Route element={<ProtectedRoute requiredRole="admin"><AdminMonitoringTracesAltPage /></ProtectedRoute>} path="/admin/monitoring/traces" />

      {/* Agent Pages - Protected */}
      <Route element={<ProtectedRoute requiredRole="agent"><AgentDashboardPage /></ProtectedRoute>} path="/agent-dashboard" />
      <Route element={<ProtectedRoute requiredRole="agent"><AgentEarningsPage /></ProtectedRoute>} path="/agent-earnings" />
      <Route element={<ProtectedRoute requiredRole="agent"><AgentAnalyticsPage /></ProtectedRoute>} path="/agent-analytics" />
      <Route element={<ProtectedRoute requiredRole="agent"><AgentInquiriesPage /></ProtectedRoute>} path="/agent-inquiries" />
      <Route element={<ProtectedRoute requiredRole="agent"><AgentListingsPage /></ProtectedRoute>} path="/agent-listings" />
      <Route element={<ProtectedRoute requiredRole="agent"><AgentShopsPage /></ProtectedRoute>} path="/agent-shops" />

      {/* Dynamic Category Page - placed last so static route paths are never intercepted */}
      <Route element={<AppLayout><CategoryPage /></AppLayout>} path="/:category" />
    </Routes>
    </Suspense>
    </>
  )
}
