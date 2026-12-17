import { useEffect, useState } from 'react';
import { api, ApiError } from './api';

type Reading = { reading_id: string; weight_kg: number; read_at: string; status: 'PENDING_CONFIRMATION' | 'CONFIRMED' | 'DISCARDED' };
type Measurement = { measurement_id: string; weight_kg: number; captured_at: string; confirmed_at: string };
type History = { latest: Measurement | null; earlier: Measurement[] };

const when = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });

/** US-19 and US-20: the member confirms a stable scale reading and sees their own weight history. */
export function WeightPanel({ memberId, csrf }: { memberId: string; csrf: string }) {
  const [history, setHistory] = useState<History | null>(null);
  const [reading, setReading] = useState<Reading | null>(null);
  const [weight, setWeight] = useState('82.4');
  const [stable, setStable] = useState(true);
  const [connected, setConnected] = useState(true);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState('');
  const headers = { 'X-CSRF-Token': csrf };

  async function load() {
    try { setHistory(await api<History>(`/members/${memberId}/weight-history`)); }
    catch (failure) { setMessage(failure instanceof ApiError ? failure.message : 'Weight history is unavailable.'); }
  }
  useEffect(() => { void load(); }, [memberId]);

  async function run(step: () => Promise<void>) {
    setPending(true); setMessage('');
    try { await step(); }
    catch (failure) { setMessage(failure instanceof ApiError ? failure.message : 'Please try again.'); }
    finally { setPending(false); }
  }

  const readScale = () => run(async () => {
    // Simulated scale: these are the fields the connected scale supplies through IScaleInput.
    const body = connected ? { connected, weight_kg: Number(weight), stable } : { connected };
    setReading(await api<Reading>(`/members/${memberId}/weight-readings`, 'POST', body, headers));
  });
  const decide = (action: 'confirm' | 'reject') => run(async () => {
    if (!reading) return;
    await api<Reading>(`/members/${memberId}/weight-readings/${reading.reading_id}/${action}`, 'POST', undefined, headers);
    setReading(null);
    setMessage(action === 'confirm' ? 'Saved to your weight history.' : 'Reading discarded. Nothing was saved.');
    await load();
  });

  return <div className="face-card" aria-labelledby="weight-title">
    <span className="small-label" id="weight-title">WEIGHT · CONNECTED SCALE</span>
    <strong>{history?.latest ? `Last accepted: ${history.latest.weight_kg.toFixed(1)} kg · ${when(history.latest.confirmed_at)}` : 'No saved weight yet.'}</strong>
    {reading
      ? <div className="weight-check">
        <span className="weight-value">{reading.weight_kg.toFixed(1)} kg</span>
        <p>Is this your weight? Only a confirmed reading is saved.</p>
        <div className="actions"><button className="button primary" onClick={() => void decide('confirm')} disabled={pending}>Confirm and save</button>
          <button className="button secondary" onClick={() => void decide('reject')} disabled={pending}>Reject</button></div>
      </div>
      : <>
        <div className="scale-sim">
          <label>Scale shows <input type="number" step="0.1" value={weight} onChange={e => setWeight(e.target.value)} disabled={pending || !connected} /> kg</label>
          <label className="consent"><input type="checkbox" checked={stable} onChange={e => setStable(e.target.checked)} disabled={pending || !connected} /> Standing still (stable reading)</label>
          <label className="consent"><input type="checkbox" checked={connected} onChange={e => setConnected(e.target.checked)} disabled={pending} /> Scale connected</label>
        </div>
        <button className="button secondary" onClick={() => void readScale()} disabled={pending}>Step on the scale</button>
      </>}
    {message && <p role="status">{message}</p>}
    {history && history.earlier.length > 0 && <ul className="weight-history">
      {history.earlier.slice(0, 5).map(m => <li key={m.measurement_id}><span>{m.weight_kg.toFixed(1)} kg</span><span>{when(m.confirmed_at)}</span></li>)}
    </ul>}
  </div>;
}
