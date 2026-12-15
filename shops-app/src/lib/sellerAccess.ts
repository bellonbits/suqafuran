export type EffectiveVerificationStatus =
  | 'approved'
  | 'pending'
  | 'rejected'
  | 'failed'
  | 'not_submitted';

/**
 * Resolve the authoritative verification status for UI display.
 * Unsuccessful states (rejected/denied/failed/pending/not_submitted) never
 * resolve to 'approved'.
 */
export function getVerificationStatus(user: any): EffectiveVerificationStatus {
  if (!user) return 'not_submitted';

  const rawStatus =
    typeof user.verification_status === 'string'
      ? user.verification_status.trim().toLowerCase()
      : '';
  const autoStatus =
    typeof user.auto_verification_status === 'string'
      ? user.auto_verification_status.trim().toLowerCase()
      : '';

  if (rawStatus === 'rejected' || rawStatus === 'denied') return 'rejected';
  if (rawStatus === 'failed' || autoStatus === 'failed') return 'failed';
  if (rawStatus === 'pending') return 'pending';
  if (rawStatus === 'not_submitted' || rawStatus === 'not_started') return 'not_submitted';

  if (user.is_verified === false) {
    return 'not_submitted';
  }

  if (
    (rawStatus === 'approved' || rawStatus === 'verified') &&
    user.is_verified !== false
  ) {
    return 'approved';
  }

  if (user.is_verified === true) {
    return 'approved';
  }

  return 'not_submitted';
}

export function isAccountVerified(user: any): boolean {
  return getVerificationStatus(user) === 'approved';
}

/**
 * Determines whether a user is verified / authorized to sell and access the Seller Dashboard.
 * Users whose verification is pending, rejected, denied, failed, or where is_verified is false are blocked.
 */
export function canUserSell(user: any): boolean {
  if (!user) return false;

  // Admins always retain access
  if (user.is_admin === true || user.role === 'admin') {
    return true;
  }

  // If the backend explicitly marks the account as not verified, block access
  if (user.is_verified === false) {
    return false;
  }

  const status = getVerificationStatus(user);
  if (
    status === 'pending' ||
    status === 'rejected' ||
    status === 'failed' ||
    status === 'not_submitted'
  ) {
    return false;
  }

  return Boolean(user.is_verified === true && status === 'approved');
}
