import React, { useState, useEffect } from 'react';
import { DashboardLayout } from '@/components/DashboardLayout';
import { ADMIN_NAV_ITEMS } from '@/navigation';
import { AnalyticsTabs } from '@/components/analytics/AnalyticsTabs';
import {
  ShieldCheck,
  UserPlus,
  Lock,
  Mail,
  CheckCircle2,
  XCircle,
  Clock,
  MoreVertical,
  Trash2,
  Edit,
  History,
  AlertCircle,
} from 'lucide-react';
import api from '@/lib/api';

interface TeamMember {
  id: string;
  email: string;
  access_level: 'admin' | 'viewer';
  permissions: string[];
  status: 'active' | 'pending' | 'revoked';
  invited_at: string;
  last_access_at: string | null;
  notes?: string;
}

interface AuditRecord {
  id: string;
  action: string;
  target_email: string;
  details: string;
  created_at: string;
}

const ALL_PERMISSIONS = [
  { id: 'overview', label: 'Marketplace Overview', desc: 'KPIs, growth rates, funnels' },
  { id: 'buyers', label: 'Buyer Analytics', desc: 'Searches, demand, devices' },
  { id: 'sellers', label: 'Seller Analytics', desc: 'Shops, rankings, velocity' },
  { id: 'platform', label: 'Platform Analytics', desc: 'Catalog health, channels' },
  { id: 'ga4', label: 'GA4 & GTM Telemetry', desc: 'DataLayer, live telemetry' },
  { id: 'assistant', label: 'AI Analytics Assistant', desc: 'Grounded intelligence chat' },
];

export default function AdminAnalyticsAccessPage() {
  const [members, setMembers] = useState<TeamMember[]>([]);
  const [audits, setAudits] = useState<AuditRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [showInviteModal, setShowInviteModal] = useState(false);

  // Form State
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteLevel, setInviteLevel] = useState<'admin' | 'viewer'>('viewer');
  const [selectedPermissions, setSelectedPermissions] = useState<string[]>([
    'overview',
    'buyers',
    'sellers',
    'platform',
    'ga4',
    'assistant',
  ]);
  const [inviteNotes, setInviteNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const fetchAccessData = async () => {
    setLoading(true);
    try {
      const res = await api.get('/admin/analytics/access');
      setMembers(res.data.members || []);
      setAudits(res.data.audits || []);
    } catch (err: any) {
      console.error('Failed to load team access:', err);
      setMembers([]);
      setAudits([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchAccessData();
  }, []);

  const handleTogglePermission = (permId: string) => {
    setSelectedPermissions((prev) =>
      prev.includes(permId) ? prev.filter((p) => p !== permId) : [...prev, permId]
    );
  };

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inviteEmail.trim() || submitting) return;

    setSubmitting(true);
    setMessage(null);
    try {
      await api.post('/admin/analytics/access/invite', {
        email: inviteEmail.trim(),
        access_level: inviteLevel,
        permissions: selectedPermissions,
        notes: inviteNotes.trim() || undefined,
      });
      setMessage(`Successfully granted analytics access to ${inviteEmail}`);
      setShowInviteModal(false);
      setInviteEmail('');
      setInviteNotes('');
      fetchAccessData();
    } catch (err: any) {
      console.error('Invite failed:', err);
      setMessage(err.response?.data?.detail || 'Failed to grant access');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRevoke = async (memberId: string, currentStatus: string) => {
    try {
      const newStatus = currentStatus === 'active' ? 'revoked' : 'active';
      await api.patch(`/admin/analytics/access/${memberId}`, { status: newStatus });
      fetchAccessData();
    } catch (err) {
      console.error('Status update failed:', err);
    }
  };

  const handleDelete = async (memberId: string) => {
    if (!confirm('Are you sure you want to remove this team member from analytics access?')) return;
    try {
      await api.delete(`/admin/analytics/access/${memberId}`);
      fetchAccessData();
    } catch (err) {
      console.error('Delete failed:', err);
    }
  };

  return (
    <DashboardLayout title="Analytics Team Access" navItems={ADMIN_NAV_ITEMS} userRole="admin">
      <div className="min-h-screen bg-slate-50 dark:bg-neutral-950 flex flex-col">
        <AnalyticsTabs />

        <div className="max-w-[1600px] w-full mx-auto p-4 sm:p-6 space-y-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-xl bg-orange-600 flex items-center justify-center text-white shadow-sm">
                  <ShieldCheck className="w-5 h-5" />
                </div>
                <div>
                  <h1 className="text-xl sm:text-2xl font-bold text-slate-900 dark:text-white">
                    Team Access & Permissions
                  </h1>
                  <p className="text-xs sm:text-sm text-slate-500 dark:text-neutral-400">
                    Grant, audit, and restrict access across Suqafuran business intelligence dashboards
                  </p>
                </div>
              </div>
            </div>

            <button
              onClick={() => setShowInviteModal(true)}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-orange-600 hover:bg-orange-700 text-white text-xs sm:text-sm font-semibold shadow-sm transition-all self-start sm:self-auto"
            >
              <UserPlus className="w-4 h-4" />
              <span>Invite Team Member</span>
            </button>
          </div>

          {message && (
            <div className="p-3 rounded-lg bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 text-xs text-emerald-800 dark:text-emerald-300 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
              <span>{message}</span>
            </div>
          )}

          {/* Members Table */}
          <div className="bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-800 rounded-2xl shadow-sm overflow-hidden">
            <div className="p-4 sm:p-5 border-b border-slate-200 dark:border-neutral-800 flex items-center justify-between">
              <div>
                <h3 className="font-semibold text-slate-900 dark:text-white text-sm">
                  Authorized Team Members ({members.length})
                </h3>
                <p className="text-xs text-slate-500 dark:text-neutral-400 mt-0.5">
                  Granular role-based permissions governing dashboard visibility
                </p>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-neutral-800/60 border-b border-slate-200 dark:border-neutral-800 text-slate-600 dark:text-neutral-400">
                  <tr>
                    <th className="py-3 px-4 font-semibold">User / Email</th>
                    <th className="py-3 px-4 font-semibold">Role</th>
                    <th className="py-3 px-4 font-semibold">Dashboard Permissions</th>
                    <th className="py-3 px-4 font-semibold">Status</th>
                    <th className="py-3 px-4 font-semibold">Last Access</th>
                    <th className="py-3 px-4 font-semibold text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-neutral-800">
                  {members.map((m) => (
                    <tr key={m.id} className="hover:bg-slate-50/50 dark:hover:bg-neutral-800/40 transition-colors">
                      <td className="py-3.5 px-4">
                        <div className="font-semibold text-slate-900 dark:text-white">{m.email}</div>
                        {m.notes && <div className="text-[11px] text-slate-400 mt-0.5">{m.notes}</div>}
                      </td>
                      <td className="py-3.5 px-4">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider ${
                            m.access_level === 'admin'
                              ? 'bg-purple-100 text-purple-700 dark:bg-purple-950 dark:text-purple-300'
                              : 'bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300'
                          }`}
                        >
                          {m.access_level === 'admin' ? 'Admin' : 'Viewer'}
                        </span>
                      </td>
                      <td className="py-3.5 px-4">
                        <div className="flex flex-wrap gap-1 max-w-xs">
                          {m.access_level === 'admin' ? (
                            <span className="text-[10px] px-2 py-0.5 bg-slate-100 dark:bg-neutral-800 text-slate-700 dark:text-neutral-300 rounded-sm font-medium">
                              Full Suite Access
                            </span>
                          ) : (
                            m.permissions.map((p) => (
                              <span
                                key={p}
                                className="text-[10px] px-1.5 py-0.5 bg-slate-100 dark:bg-neutral-800 text-slate-700 dark:text-neutral-300 rounded-sm font-medium uppercase"
                              >
                                {p}
                              </span>
                            ))
                          )}
                        </div>
                      </td>
                      <td className="py-3.5 px-4">
                        <span
                          className={`inline-flex items-center gap-1 text-[11px] font-medium ${
                            m.status === 'active'
                              ? 'text-emerald-600 dark:text-emerald-400'
                              : 'text-rose-600 dark:text-rose-400'
                          }`}
                        >
                          {m.status === 'active' ? (
                            <CheckCircle2 className="w-3.5 h-3.5" />
                          ) : (
                            <XCircle className="w-3.5 h-3.5" />
                          )}
                          <span className="capitalize">{m.status}</span>
                        </span>
                      </td>
                      <td className="py-3.5 px-4 text-slate-500 dark:text-neutral-400 text-[11px]">
                        {m.last_access_at ? new Date(m.last_access_at).toLocaleDateString() : 'Never'}
                      </td>
                      <td className="py-3.5 px-4 text-right space-x-2">
                        <button
                          onClick={() => handleRevoke(m.id, m.status)}
                          className="px-2 py-1 text-[11px] rounded-md font-medium border border-slate-200 dark:border-neutral-700 hover:bg-slate-100 dark:hover:bg-neutral-800 text-slate-700 dark:text-neutral-300"
                        >
                          {m.status === 'active' ? 'Revoke' : 'Reactivate'}
                        </button>
                        <button
                          onClick={() => handleDelete(m.id)}
                          className="p-1 text-slate-400 hover:text-rose-600 rounded-md transition-colors"
                          title="Delete access"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Audit Trail */}
          <div className="bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-800 rounded-2xl p-4 sm:p-5 shadow-sm">
            <div className="flex items-center gap-2 mb-3">
              <History className="w-4 h-4 text-slate-500" />
              <h3 className="font-semibold text-slate-900 dark:text-white text-sm">
                Access Audit Log
              </h3>
            </div>
            <div className="space-y-2 max-h-48 overflow-y-auto">
              {audits.length === 0 ? (
                <p className="text-xs text-slate-400">No audit events recorded yet.</p>
              ) : (
                audits.map((a) => (
                  <div
                    key={a.id}
                    className="flex items-center justify-between p-2 rounded-lg bg-slate-50 dark:bg-neutral-800/40 border border-slate-100 dark:border-neutral-800 text-xs"
                  >
                    <div>
                      <span className="font-semibold text-slate-800 dark:text-neutral-200">{a.action}</span>
                      <span className="text-slate-500 dark:text-neutral-400 ml-2">for {a.target_email}</span>
                      <p className="text-[11px] text-slate-400 mt-0.5">{a.details}</p>
                    </div>
                    <span className="text-[10px] text-slate-400">
                      {a.created_at ? new Date(a.created_at).toLocaleString() : ''}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>

        {/* Invite Member Modal */}
        {showInviteModal && (
          <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
            <div className="bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-800 rounded-2xl max-w-lg w-full p-5 sm:p-6 shadow-xl">
              <h3 className="text-base font-bold text-slate-900 dark:text-white mb-1">
                Grant Analytics Access
              </h3>
              <p className="text-xs text-slate-500 dark:text-neutral-400 mb-4">
                Authorize an executive or team member to access marketplace intelligence
              </p>

              <form onSubmit={handleInvite} className="space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 dark:text-neutral-300 mb-1">
                    Team Member Email
                  </label>
                  <input
                    type="email"
                    required
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    placeholder="colleague@suqafuran.com"
                    className="w-full text-xs px-3 py-2 bg-slate-50 dark:bg-neutral-800 border border-slate-200 dark:border-neutral-700 rounded-lg text-slate-900 dark:text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 dark:text-neutral-300 mb-1">
                    Access Level
                  </label>
                  <select
                    value={inviteLevel}
                    onChange={(e) => setInviteLevel(e.target.value as any)}
                    className="w-full text-xs px-3 py-2 bg-slate-50 dark:bg-neutral-800 border border-slate-200 dark:border-neutral-700 rounded-lg text-slate-900 dark:text-white"
                  >
                    <option value="viewer">Analytics Viewer (Scoped to selected tabs)</option>
                    <option value="admin">Analytics Administrator (Full access & permissions)</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 dark:text-neutral-300 mb-2">
                    Permitted Dashboards
                  </label>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {ALL_PERMISSIONS.map((perm) => {
                      const checked = selectedPermissions.includes(perm.id);
                      return (
                        <label
                          key={perm.id}
                          className={`flex items-start gap-2 p-2 rounded-lg border text-xs cursor-pointer transition-colors ${
                            checked
                              ? 'border-orange-500 bg-orange-50/50 dark:bg-orange-950/20'
                              : 'border-slate-200 dark:border-neutral-800'
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => handleTogglePermission(perm.id)}
                            className="mt-0.5 rounded-sm text-orange-600"
                          />
                          <div>
                            <div className="font-semibold text-slate-900 dark:text-white">{perm.label}</div>
                            <div className="text-[10px] text-slate-400">{perm.desc}</div>
                          </div>
                        </label>
                      );
                    })}
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 dark:text-neutral-300 mb-1">
                    Role / Notes
                  </label>
                  <input
                    type="text"
                    value={inviteNotes}
                    onChange={(e) => setInviteNotes(e.target.value)}
                    placeholder="e.g. Category Manager - Electronics"
                    className="w-full text-xs px-3 py-2 bg-slate-50 dark:bg-neutral-800 border border-slate-200 dark:border-neutral-700 rounded-lg text-slate-900 dark:text-white"
                  />
                </div>

                <div className="flex justify-end gap-2 pt-3 border-t border-slate-100 dark:border-neutral-800">
                  <button
                    type="button"
                    onClick={() => setShowInviteModal(false)}
                    className="px-3 py-2 text-xs font-medium rounded-lg border border-slate-200 dark:border-neutral-700 text-slate-700 dark:text-neutral-300"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={submitting}
                    className="px-4 py-2 text-xs font-semibold rounded-lg bg-orange-600 hover:bg-orange-700 text-white shadow-sm"
                  >
                    {submitting ? 'Granting Access...' : 'Confirm & Invite'}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}
