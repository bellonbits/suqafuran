/**
 * Determines whether a user is verified / authorized to sell and access the Seller Dashboard.
 * Users whose verification is pending, rejected, or where is_verified is false are blocked.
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

  const status = typeof user.verification_status === 'string' ? user.verification_status.toLowerCase() : '';
  if (status === 'pending' || status === 'rejected') {
    return false;
  }

  return Boolean(
    user.is_verified === true ||
    user.seller_verified === true ||
    status === 'verified' ||
    status === 'approved'
  );
}
