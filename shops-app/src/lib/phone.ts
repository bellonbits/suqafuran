/**
 * Phone number normalization & API error extraction utilities for East African
 * marketplace registration and authentication.
 */

export function formatE164Phone(countryCode: string, localInput: string): string {
  const cleanCode = countryCode.startsWith('+') ? countryCode : `+${countryCode}`;
  const codeDigits = cleanCode.replace(/\D/g, '');
  let digits = (localInput || '').replace(/\D/g, '');

  // Strip international 00 prefix if user pasted 00254...
  if (digits.startsWith('00')) {
    digits = digits.slice(2);
  }

  // Strip duplicated country code if user pasted +2547... or 2547... into local input
  if (codeDigits && digits.startsWith(codeDigits) && digits.length >= codeDigits.length + 7) {
    digits = digits.slice(codeDigits.length);
  }

  // Strip trunk leading zero(s) (e.g. 0712345678 -> 712345678)
  digits = digits.replace(/^0+/, '');

  return `${cleanCode}${digits}`;
}

export function extractApiError(err: any, fallback: string): string {
  const data = err?.response?.data;
  if (typeof data?.detail === 'string' && data.detail.trim()) {
    return data.detail;
  }
  if (Array.isArray(data?.detail) && data.detail.length > 0) {
    const first = data.detail[0];
    if (typeof first?.msg === 'string') return first.msg;
  }
  if (typeof data?.error === 'string' && data.error.trim()) {
    return data.error;
  }
  if (err?.response?.status === 429) {
    return 'Too many attempts. Please wait a minute and try again.';
  }
  if (typeof err?.message === 'string' && err.message === 'Network Error') {
    return 'Network error. Please check your internet connection and try again.';
  }
  return fallback;
}
