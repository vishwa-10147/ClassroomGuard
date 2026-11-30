import { useEffect, useState } from 'react';
import { AlertCircle, Download, Loader2 } from 'lucide-react';
import { cn } from '@/utils/cn';
import { desktop, type DesktopUpdateState } from '@/services/desktop/bridge';

/**
 * Desktop app only: a download icon appears in the top bar when a new version is published on
 * GitHub Releases. One click downloads it, installs it and restarts the app on the new version.
 */
export function UpdateButton() {
  const [state, setState] = useState<DesktopUpdateState>(() => desktop?.update?.getState() ?? { status: 'idle' });

  useEffect(() => desktop?.update?.onChange(setState), []);

  if (!desktop?.update || state.status === 'idle') return null;

  const busy = state.status === 'downloading' || state.status === 'installing';
  const label =
    state.status === 'available'
      ? `Update to version ${state.version} is available. Click to download and install it; the app restarts on the new version.`
      : state.status === 'downloading'
        ? `Downloading version ${state.version}: ${state.percent ?? 0}%`
        : state.status === 'installing'
          ? `Installing version ${state.version}. The app will restart.`
          : `${state.message ?? 'The update failed.'} Click to try again.`;

  return (
    <button
      type="button"
      onClick={() => desktop?.update?.download()}
      disabled={busy}
      title={label}
      aria-label={label}
      className={cn(
        'relative flex items-center gap-1.5 rounded-md p-2 transition-colors',
        state.status === 'error'
          ? 'text-cg-status-error hover:bg-cg-status-error/10'
          : 'text-cg-brand hover:bg-cg-bg-tertiary',
        busy && 'cursor-default'
      )}
    >
      {state.status === 'available' && (
        <>
          <Download className="h-5 w-5" />
          <span className="absolute right-1 top-1 h-2 w-2 rounded-full bg-green-500" aria-hidden="true" />
        </>
      )}
      {state.status === 'downloading' && (
        <>
          <Loader2 className="h-5 w-5 animate-spin" />
          <span className="text-xs font-medium tabular-nums">{state.percent ?? 0}%</span>
        </>
      )}
      {state.status === 'installing' && (
        <>
          <Loader2 className="h-5 w-5 animate-spin" />
          <span className="hidden text-xs font-medium sm:inline">Installing…</span>
        </>
      )}
      {state.status === 'error' && <AlertCircle className="h-5 w-5" />}
    </button>
  );
}
