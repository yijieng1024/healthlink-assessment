import { formatWhen } from './format';

describe('formatWhen', () => {
  // 23:30 on New Year's Eve in Malaysia, still the afternoon in UTC
  beforeEach(() => vi.useFakeTimers({ now: new Date('2026-12-31T15:30:00Z') }));
  afterEach(() => vi.useRealTimers());

  it('names today and tomorrow by the date in Malaysia', () => {
    expect(formatWhen('2026-12-31T15:30:00+08:00')).toBe('Today, 3:30 PM');
    expect(formatWhen('2027-01-01T15:30:00+08:00')).toBe('Tomorrow, 3:30 PM');
  });

  it('writes other dates in full', () => {
    expect(formatWhen('2027-01-02T15:30:00+08:00')).toBe('02 Jan 2027, 3:30 PM');
    expect(formatWhen('2026-12-30T15:30:00+08:00')).toBe('30 Dec 2026, 3:30 PM');
  });
});
