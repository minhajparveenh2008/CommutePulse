import { useEffect, useState } from 'react';
import { BusFront, ChevronRight, CreditCard, IndianRupee, Users } from 'lucide-react';
import { api, ApiError } from '../services/api';
import type { EtmBusState } from '../types/commutepulse';

export function EtmPage() {
  const [buses, setBuses] = useState<EtmBusState[]>([]);
  const [selectedBusId, setSelectedBusId] = useState('');
  const [boardingStopUid, setBoardingStopUid] = useState('');
  const [passengerCount, setPassengerCount] = useState(1);
  const [destinationUid, setDestinationUid] = useState('');
  const [paymentMode, setPaymentMode] = useState<'CASH' | 'UPI'>('CASH');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const state = buses.find((bus) => bus.bus_id === selectedBusId) ?? null;
  const boardingIndex = state
    ? state.stops.findIndex((stop) => stop.stop_uid === boardingStopUid)
    : -1;
  const destinationStops = state && boardingIndex >= 0
    ? state.stops.slice(boardingIndex + 1)
    : [];

  const load = async () => {
    setLoading(true);
    try {
      const result = await api.getEtmBuses();
      setBuses(result.buses);
      if (!selectedBusId && result.buses[0]) setSelectedBusId(result.buses[0].bus_id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load conductor buses.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  useEffect(() => {
    if (state && destinationUid) {
      const valid = state.stops.slice(
        state.stops.findIndex((stop) => stop.stop_uid === boardingStopUid) + 1,
      ).some((stop) => stop.stop_uid === destinationUid);
      if (!valid) setDestinationUid('');
    }
  }, [selectedBusId, state, boardingStopUid, destinationUid]);

  useEffect(() => {
    if (state) {
      setBoardingStopUid((current) =>
        state.stops.some((stop) => stop.stop_uid === current)
          ? current
          : state.current_stop.stop_uid,
      );
    }
  }, [selectedBusId, state]);

  const updateState = (next: EtmBusState) => {
    setBuses((current) => current.map((bus) => (bus.bus_id === next.bus_id ? next : bus)));
  };

  const startTrip = async () => {
    if (!state) return;
    setError('');
    setMessage('');
    try {
      const result = await api.startEtmTrip({
        bus_id: state.bus_id,
        route_uid: state.route_uid,
      });
      updateState(result.state);
      setBoardingStopUid(result.state.current_stop.stop_uid);
      setDestinationUid('');
      setMessage('New trip started. Previous trip occupancy was cleared.');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not start a trip.');
    }
  };

  const issueTicket = async () => {
    if (!state || !boardingStopUid || !destinationUid) return;
    setError('');
    setMessage('');
    const eventId =
      typeof crypto !== 'undefined' && 'randomUUID' in crypto
        ? crypto.randomUUID()
        : `etm-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    try {
      const result = await api.issueEtmTicket({
        bus_id: state.bus_id,
        trip_uid: state.trip_uid,
        route_uid: state.route_uid,
        from_stop_uid: boardingStopUid,
        to_stop_uid: destinationUid,
        passenger_count: passengerCount,
        payment_mode: paymentMode,
        event_id: eventId,
      });
      updateState(result.state);
      setMessage(result.status === 'duplicate_ignored' ? 'Ticket already recorded.' : `Ticket issued for ${passengerCount} passenger(s).`);
      setDestinationUid('');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Ticket could not be issued.');
    }
  };

  const nextStop = async () => {
    if (!state) return;
    setError('');
    setMessage('');
    try {
      const result = await api.moveEtmNextStop(state.bus_id, state.trip_uid);
      updateState(result.state);
      setDestinationUid('');
      setMessage(
        result.status === 'final_stop'
          ? 'Bus is at the final stop.'
          : `${result.alighted_count ?? 0} passenger(s) recorded as alighted.`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not move to the next stop.');
    }
  };

  if (loading) {
    return <div className="rounded-3xl border border-line bg-card p-6 text-sm font-semibold text-ink-muted">Loading conductor console...</div>;
  }

  if (!buses.length) {
    return (
      <div className="rounded-3xl border border-line bg-card p-6">
        <h1 className="text-xl font-bold">Conductor ETM</h1>
        <p className="mt-2 text-sm text-ink-muted">No existing bus assignments are available in CommutePulse.</p>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[620px] space-y-4 pb-4">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-moss">Conductor console</p>
          <h1 className="mt-1 text-2xl font-bold">Issue ticket</h1>
        </div>
        <span className="rounded-full border border-sun/50 bg-sun/15 px-3 py-1 text-xs font-bold text-ink">Conductor recorded</span>
      </div>

      <section className="rounded-3xl border border-line bg-card p-4 shadow-sm">
        <label className="text-xs font-bold uppercase tracking-wide text-ink-muted" htmlFor="bus">Assigned bus</label>
        <select
          id="bus"
          value={selectedBusId}
          onChange={(event) => {
            setSelectedBusId(event.target.value);
            setBoardingStopUid('');
            setDestinationUid('');
            setMessage('');
          }}
          className="mt-2 h-12 w-full rounded-2xl border border-line bg-white px-3 font-bold"
        >
          {buses.map((bus) => (
            <option key={bus.bus_id} value={bus.bus_id}>
              {bus.bus_id} · {bus.route_short_name}
            </option>
          ))}
        </select>

        {state && (
          <button
            type="button"
            onClick={() => void startTrip()}
            className="mt-3 h-10 w-full rounded-2xl border border-line bg-canvas text-sm font-bold"
          >
            Start new trip · {state.trip_uid}
          </button>
        )}

        {state && (
          <div className="mt-3 grid grid-cols-2 gap-3">
            <div className="rounded-2xl bg-night p-3 text-white">
              <div className="flex items-center gap-2 text-xs text-white/70"><BusFront className="h-4 w-4" /> Current stop</div>
              <p className="mt-1 font-bold">{state.current_stop.name}</p>
            </div>
            <div className="rounded-2xl border border-line bg-canvas p-3">
              <div className="flex items-center gap-2 text-xs text-ink-muted"><Users className="h-4 w-4" /> Onboard</div>
              <p className="mt-1 text-lg font-bold">{state.onboard_passengers}/{state.capacity}</p>
              <p className="text-xs font-bold text-moss">{state.occupancy_pct}% · {state.crowd_level}</p>
            </div>
          </div>
        )}
      </section>

      {state && (
        <>
          <section className="rounded-3xl border border-line bg-card p-4">
            <label className="text-xs font-bold uppercase tracking-wide text-ink-muted" htmlFor="boarding-stop">Boarding stop</label>
            <select
              id="boarding-stop"
              value={boardingStopUid}
              onChange={(event) => setBoardingStopUid(event.target.value)}
              className="mt-2 h-12 w-full rounded-2xl border border-line bg-white px-3 font-bold"
            >
              {state.stops.map((stop) => (
                <option key={stop.stop_uid} value={stop.stop_uid}>{stop.sequence + 1}. {stop.name}</option>
              ))}
            </select>
          </section>

          <section className="rounded-3xl border border-line bg-card p-4">
            <p className="text-xs font-bold uppercase tracking-wide text-ink-muted">Upcoming stops</p>
            <div className="mt-2 flex gap-2 overflow-x-auto pb-1">
              {destinationStops.map((stop) => (
                <button
                  key={stop.stop_uid}
                  type="button"
                  onClick={() => setDestinationUid(stop.stop_uid)}
                  className={`min-w-[150px] rounded-2xl border px-3 py-2 text-left text-sm font-bold ${
                    destinationUid === stop.stop_uid ? 'border-sun bg-sun/15' : 'border-line bg-white'
                  }`}
                >
                  {stop.name}
                </button>
              ))}
              {!destinationStops.length && <p className="text-sm text-ink-muted">No destination after the selected boarding stop.</p>}
            </div>
          </section>

          <section className="rounded-3xl border border-line bg-card p-4">
            <label className="text-xs font-bold uppercase tracking-wide text-ink-muted" htmlFor="destination">Destination</label>
            <select
              id="destination"
              value={destinationUid}
              onChange={(event) => setDestinationUid(event.target.value)}
              className="mt-2 h-12 w-full rounded-2xl border border-line bg-white px-3 font-bold"
            >
              <option value="">Select destination</option>
              {destinationStops.map((stop) => (
                <option key={stop.stop_uid} value={stop.stop_uid}>{stop.name}</option>
              ))}
            </select>

            <div className="mt-4 grid grid-cols-2 gap-3">
              <label className="text-xs font-bold uppercase tracking-wide text-ink-muted">
                Passenger count
                <input
                  type="number"
                  min={1}
                  max={50}
                  value={passengerCount}
                  onChange={(event) => setPassengerCount(Math.max(1, Math.min(50, Number(event.target.value) || 1)))}
                  className="mt-2 h-12 w-full rounded-2xl border border-line bg-white px-3 text-base font-bold"
                />
              </label>
              <div>
                <p className="text-xs font-bold uppercase tracking-wide text-ink-muted">Payment</p>
                <div className="mt-2 grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setPaymentMode('CASH')}
                    className={`h-12 rounded-2xl border text-sm font-bold ${paymentMode === 'CASH' ? 'border-sun bg-sun/15' : 'border-line bg-white'}`}
                  >
                    <IndianRupee className="mr-1 inline h-4 w-4" />Cash
                  </button>
                  <button
                    type="button"
                    onClick={() => setPaymentMode('UPI')}
                    className={`h-12 rounded-2xl border text-sm font-bold ${paymentMode === 'UPI' ? 'border-sun bg-sun/15' : 'border-line bg-white'}`}
                  >
                    <CreditCard className="mr-1 inline h-4 w-4" />UPI
                  </button>
                </div>
              </div>
            </div>

            <button
              type="button"
              disabled={!destinationUid}
              onClick={() => void issueTicket()}
              className="mt-4 h-12 w-full rounded-2xl bg-sun text-sm font-bold text-ink disabled:cursor-not-allowed disabled:opacity-40"
            >
              Issue ticket
            </button>
          </section>

          <section className="rounded-3xl border border-line bg-card p-4">
            <div className="flex items-center justify-between text-sm">
              <div>
                <p className="font-bold">Waiting: {state.waiting_passengers}</p>
                <p className="text-xs text-ink-muted">Left behind: {state.left_behind_passengers}</p>
              </div>
              <button
                type="button"
                onClick={() => void nextStop()}
                className="inline-flex h-11 items-center gap-2 rounded-2xl border border-line bg-white px-4 text-sm font-bold"
              >
                Next stop <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </section>
        </>
      )}

      {message && <div className="rounded-2xl border border-moss/30 bg-moss/10 px-4 py-3 text-sm font-bold text-moss">{message}</div>}
      {error && <div className="rounded-2xl border border-red-400/40 bg-red-50 px-4 py-3 text-sm font-bold text-red-700">{error}</div>}
    </div>
  );
}
