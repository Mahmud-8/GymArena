import { useEffect, useState } from 'react';
import { api, ApiError } from './api';

type Enrollment = { member_id: string; status: 'NOT_ENROLLED' | 'AGREED' | 'ENROLLED' | 'WITHDRAWN'; agreed_at: string | null; withdrawn_at: string | null };

export const LAST_FACE = 'gymarena-last-simulated-face';

/** US-22: the member agrees to face recognition or withdraws; the member code always keeps working. */
export function FacePanel({ memberId, csrf }: { memberId: string; csrf: string }) {
  const [enrollment, setEnrollment] = useState<Enrollment | null>(null);
  const [agree, setAgree] = useState(false);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState('');

  useEffect(() => {
    let active = true;
    api<Enrollment>(`/members/${memberId}/face-enrollment`)
      .then(value => { if (active) setEnrollment(value); })
      .catch(failure => { if (active) setMessage(failure instanceof ApiError ? failure.message : 'Face recognition is unavailable.'); });
    return () => { active = false; };
  }, [memberId]);

  async function change(method: 'POST' | 'DELETE') {
    setPending(true); setMessage('');
    try {
      const value = await api<Enrollment>(`/members/${memberId}/face-enrollment`, method, method === 'POST' ? { agreed: agree } : undefined, { 'X-CSRF-Token': csrf });
      setEnrollment(value); setAgree(false);
      if (method === 'POST') sessionStorage.setItem(LAST_FACE, memberId);
      setMessage(method === 'POST' ? 'Your face reference is saved. You can withdraw at any time.' : 'Your face reference was removed. Your member code still opens your profile.');
    } catch (failure) {
      setMessage(failure instanceof ApiError ? failure.message : 'Please try again.');
    } finally { setPending(false); }
  }

  const enrolled = enrollment?.status === 'ENROLLED';
  return <div className="face-card" aria-labelledby="face-title">
    <span className="small-label" id="face-title">FACE RECOGNITION · OPTIONAL</span>
    <strong>{enrolled ? 'Your face is enrolled.' : enrollment?.status === 'WITHDRAWN' ? 'You withdrew your agreement.' : 'Not enrolled.'}</strong>
    {enrolled
      ? <button className="button secondary" onClick={() => void change('DELETE')} disabled={pending}>Withdraw my agreement</button>
      : <>
        <label className="consent"><input type="checkbox" checked={agree} onChange={e => setAgree(e.target.checked)} disabled={pending} /> I agree that GymArena stores an encrypted reference of my face to suggest my profile. I can withdraw at any time.</label>
        <button className="button secondary" onClick={() => void change('POST')} disabled={pending || !agree}>Look at the camera and enroll</button>
      </>}
    {message && <p role="status">{message}</p>}
  </div>;
}
