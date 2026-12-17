import { useState } from 'react';
import { api, ApiError } from './api';
import { LAST_FACE } from './FacePanel';

type Check = { suggested: boolean; first_name: string | null };

/** A face only suggests a profile; the member still confirms with their private code (FR-12). */
export function FaceCheck({ onUseCode, onBack }: { onUseCode: () => void; onBack: () => void }) {
  const [result, setResult] = useState<Check | null>(null);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);

  async function look() {
    setPending(true); setError('');
    try {
      // The prototype camera recognises the last face enrolled on this kiosk.
      const label = sessionStorage.getItem(LAST_FACE) ?? 'unknown-visitor';
      setResult(await api<Check>('/face-identifications', 'POST', { sample_label: label }));
    } catch (failure) { setError(failure instanceof ApiError ? failure.message : 'Please try again.'); }
    finally { setPending(false); }
  }

  return <section className="form-panel" aria-labelledby="face-check-title">
    <p className="eyebrow">FACE CHECK-IN</p>
    <h1 id="face-check-title">Look at<br />the camera.</h1>
    <p className="lead">If you enrolled your face, we suggest your profile. You always confirm with your member code.</p>
    {result && <div role="status" className="notice">{result.suggested ? `Are you ${result.first_name}? Confirm with your member code.` : 'No enrolled face matched. Please use your member code.'}</div>}
    {error && <span className="field-error" role="alert">{error}</span>}
    <div className="actions">
      <button className="button primary" onClick={() => void look()} disabled={pending}>{pending ? 'Looking…' : 'Check my face'}<span aria-hidden="true">↗</span></button>
      <button className="button secondary" onClick={onUseCode}>Use my member code</button>
      <button className="button text-button" onClick={onBack}>Back</button>
    </div>
  </section>;
}
