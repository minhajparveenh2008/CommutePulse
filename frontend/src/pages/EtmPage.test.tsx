import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { EtmPage } from './EtmPage';

vi.mock('../services/api', () => ({
  ApiError: class ApiError extends Error {},
  api: {
    getEtmBuses: vi.fn(),
    getEtmState: vi.fn(),
    startEtmTrip: vi.fn(),
    issueEtmTicket: vi.fn(),
    moveEtmNextStop: vi.fn(),
  },
}));

import { api } from '../services/api';

const busState = {
  bus_id: 'TEST:BUS1',
  trip_uid: 'TEST:TRIP-A',
  route_uid: 'TEST:ROUTE1',
  route_short_name: '1',
  route_long_name: 'Test Route',
  capacity: 65,
  current_stop: { sequence: 0, stop_uid: 'TEST:STOP1', name: 'First Stop' },
  upcoming_stops: [
    { sequence: 1, stop_uid: 'TEST:STOP2', name: 'Second Stop' },
  ],
  stops: [
    { sequence: 0, stop_uid: 'TEST:STOP1', name: 'First Stop' },
    { sequence: 1, stop_uid: 'TEST:STOP2', name: 'Second Stop' },
    { sequence: 2, stop_uid: 'TEST:STOP3', name: 'Third Stop' },
  ],
  onboard_passengers: 0,
  occupancy_pct: 0,
  crowd_level: 'low',
  waiting_passengers: 0,
  left_behind_passengers: 0,
  available_capacity: 65,
  measurement_type: 'conductor_recorded',
  is_simulated: false,
  updated_at: '2026-01-01T00:00:00Z',
};

describe('Conductor ETM page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getEtmBuses).mockResolvedValue({ buses: [busState] });
  });

  it('shows assigned bus and selectable boarding and destination stops', async () => {
    render(<EtmPage />);
    await waitFor(() => expect(screen.getByLabelText('Assigned bus')).toBeInTheDocument());

    expect(screen.getByText('TEST:BUS1 · 1')).toBeInTheDocument();
    expect(screen.getByLabelText('Boarding stop')).toBeInTheDocument();
    expect(screen.getByLabelText('Destination')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Boarding stop'), {
      target: { value: 'TEST:STOP2' },
    });
    expect(screen.getByLabelText('Boarding stop')).toHaveValue('TEST:STOP2');
  });

  it('issues a ticket with the active trip and boarding stop', async () => {
    vi.mocked(api.issueEtmTicket).mockResolvedValue({
      status: 'issued',
      ticket: { event_id: 'TEST-EVENT' },
      state: { ...busState, onboard_passengers: 2, occupancy_pct: 3.1 },
    });

    render(<EtmPage />);
    await waitFor(() => expect(screen.getByLabelText('Destination')).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText('Destination'), {
      target: { value: 'TEST:STOP3' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Issue ticket' }));

    await waitFor(() => expect(api.issueEtmTicket).toHaveBeenCalledWith(
      expect.objectContaining({
        bus_id: 'TEST:BUS1',
        trip_uid: 'TEST:TRIP-A',
        route_uid: 'TEST:ROUTE1',
        from_stop_uid: 'TEST:STOP1',
        to_stop_uid: 'TEST:STOP3',
      }),
    ));
  });
});
