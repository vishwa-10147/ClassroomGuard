import { desktop } from '@/services/desktop/bridge';

/** Say why sign-in failed: a wrong password and an unreachable server need different fixes. */
export function loginErrorMessage(err: unknown): string {
  const response = (err as { response?: { status?: number; data?: { detail?: unknown } } })?.response;
  const status = response?.status;
  if (status === 401) return 'Invalid email or password. Please try again.';
  if (status === 403) return 'This account is disabled. Ask an administrator to enable it.';
  if (status === 429) return 'Too many sign-in attempts. Wait a minute, then try again.';
  const server = desktop?.serverUrl ? ` at ${desktop.serverUrl}` : '';
  if (!response || status === 502 || status === 503 || status === 504) {
    return `Cannot reach the ClassroomGuard server${server}. Make sure it is running, then try again.`;
  }
  if (status && status >= 500) return `The ClassroomGuard server${server} had a problem (error ${status}). Try again, or check its log.`;
  return 'Sign-in failed. Please try again.';
}
