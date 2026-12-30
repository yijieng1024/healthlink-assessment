import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Consultation } from './api';
import { Home } from './home';

const item = (id: number, status: Consultation['status'], start: string): Consultation => ({
  id,
  doctor_id: 2,
  doctor_name: 'Dr. Aiman Rashid',
  specialty: 'Family Medicine',
  start,
  type: 'video',
  reason: 'Headache',
  status,
});

const UPCOMING = item(1, 'Scheduled', '2099-03-10T14:00:00+08:00');
const ITEMS = [
  UPCOMING,
  item(2, 'Scheduled', '2020-03-10T14:00:00+08:00'), // already started
  item(3, 'Completed', '2020-03-09T14:00:00+08:00'),
  item(4, 'Cancelled', '2099-03-11T14:00:00+08:00'),
];
const CANCEL_URL = '/api/consultations/1/cancel';

describe('Home', () => {
  let fixture: ComponentFixture<Home>;
  let http: HttpTestingController;
  let page: HTMLElement;

  const settle = async () => {
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
  };
  const button = (text: string, root: ParentNode = page) =>
    [...root.querySelectorAll('button')].find((b) => b.textContent!.trim() === text)!;
  const rows = () => [...page.querySelectorAll('.consultations li')];
  const click = async (text: string, root?: ParentNode) => {
    button(text, root).click();
    fixture.detectChanges();
    await settle();
  };

  beforeEach(async () => {
    // jsdom has no modal dialogs
    HTMLDialogElement.prototype.showModal = function () {
      this.setAttribute('open', '');
    };
    HTMLDialogElement.prototype.close = function () {
      this.removeAttribute('open');
      this.dispatchEvent(new Event('close'));
    };
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Home);
    page = fixture.nativeElement;
    fixture.detectChanges();
    http.expectOne('/api/auth/me').flush({ id: 1, name: 'John', email: 'john@example.com' });
    http.expectOne('/api/doctors').flush([]);
    http.expectOne('/api/consultations').flush(ITEMS);
    await settle();
  });

  it('offers actions only for a booking that has not started', () => {
    expect(rows().map((row) => row.querySelectorAll('.row-actions button').length)).toEqual([
      2, 0, 0, 0,
    ]);
    expect(rows()[3].querySelector('.badge.off')!.textContent!.trim()).toBe('Cancelled');
  });

  it('asks before cancelling, and keeping the booking sends nothing', async () => {
    await click('Cancel', rows()[0]);

    const dialog = page.querySelector('dialog.confirm')!;
    expect(dialog.textContent).toContain('Dr. Aiman Rashid');
    expect(dialog.textContent).toContain('10 Mar 2099, 2:00 PM');
    expect(document.activeElement).not.toBe(button('Cancel booking', dialog));

    await click('Keep booking', dialog);

    http.expectNone(CANCEL_URL);
    expect(page.querySelector('dialog')).toBeNull();
  });

  it('cancels once, then refreshes the list', async () => {
    await click('Cancel', rows()[0]);
    const confirm = button('Cancel booking');
    confirm.click();
    confirm.click();

    http.expectOne(CANCEL_URL).flush({ ...UPCOMING, status: 'Cancelled' });
    await settle();

    expect(page.querySelector('dialog')).toBeNull();
    expect(page.querySelector('.success')!.textContent).toContain('Cancelled: Dr. Aiman Rashid');
    http.expectOne('/api/consultations');
  });

  it('explains a 409 when cancelling', async () => {
    await click('Cancel', rows()[0]);
    await click('Cancel booking');

    http
      .expectOne(CANCEL_URL)
      .flush(
        { detail: 'This consultation has already started.' },
        { status: 409, statusText: 'Conflict' },
      );
    await settle();

    expect(page.querySelector('dialog')!.textContent).toContain('already started');
    expect(button('Cancel booking').disabled).toBe(true);
    http.expectOne('/api/consultations');
  });

  it('opens the panel in change time mode', async () => {
    await click('Change time', rows()[0]);

    const panel = page.querySelector('dialog.panel')!;
    expect(panel.querySelector('h2')!.textContent).toBe('Change Time');
    expect(panel.querySelector('.current')!.textContent).toContain('Video Call');
    expect(panel.querySelector('.current')!.textContent).toContain('Headache');
    expect(panel.querySelector('input, textarea')).toBeNull();
    expect(panel.querySelectorAll('select').length).toBe(2);
  });

  const comeBack = () => {
    document.dispatchEvent(new Event('visibilitychange'));
    fixture.detectChanges();
  };
  const ONGOING = { ...UPCOMING, status: 'Ongoing' as const };

  it('shows an ongoing consultation with a badge and a message, without buttons', async () => {
    comeBack();
    http.expectOne('/api/doctors').flush([]);
    http.expectOne('/api/consultations').flush([ONGOING]);
    await settle();

    expect(rows()[0].querySelector('.badge.ongoing')!.textContent!.trim()).toBe('Ongoing');
    expect(rows()[0].textContent).toContain(
      'This consultation has started, so it can no longer be changed.',
    );
    expect(rows()[0].querySelectorAll('button').length).toBe(0);
  });

  it('refreshes without closing the panel, the row or losing typed text', async () => {
    const row = rows()[0].querySelector('details')!;
    row.open = true;
    await click('Change time', rows()[0]);
    // a new booking panel is the one with text to lose
    fixture.componentInstance['book']({
      id: 2,
      name: 'Dr. Aiman Rashid',
      specialty: 'Family Medicine',
      available_now: true,
      next_available: null,
    });
    fixture.detectChanges();
    await settle();
    const reason = page.querySelector('textarea')!;
    reason.value = 'Typed but not sent';
    reason.dispatchEvent(new Event('input'));

    comeBack();
    http.expectOne('/api/doctors').flush([]);
    http.expectOne('/api/consultations').flush([ONGOING, ...ITEMS.slice(1)]);
    await settle();

    expect(page.querySelector('textarea')).toBe(reason);
    expect(reason.value).toBe('Typed but not sent');
    expect(rows()[0].querySelector('details')).toBe(row);
    expect(row.open).toBe(true);
    expect(row.textContent).toContain('Ongoing');
  });

  it('keeps the list when a refresh fails', async () => {
    comeBack();
    const down = { status: 503, statusText: 'Down' };
    http.expectOne('/api/doctors').flush({}, down);
    http.expectOne('/api/consultations').flush({}, down);
    await settle();

    expect(rows().length).toBe(4);
  });

  it('leaves the private list alone once the login has expired', () => {
    sessionStorage.setItem('healthlink.token', `x.${btoa(JSON.stringify({ exp: 1 }))}.x`);

    comeBack();

    http.expectOne('/api/doctors');
    http.expectNone('/api/consultations');
    sessionStorage.clear();
  });
});

describe('Home on the half hour', () => {
  beforeEach(() => vi.useFakeTimers({ now: new Date('2026-03-10T13:59:00+08:00') }));
  afterEach(() => vi.useRealTimers());

  it('reloads just after each half hour', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    const http = TestBed.inject(HttpTestingController);
    TestBed.createComponent(Home);
    const loaded = async () => {
      await vi.advanceTimersByTimeAsync(0);
      TestBed.tick();
      const requests = http.match((r) => r.url === '/api/consultations');
      requests.forEach((r) => r.flush([]));
      await vi.advanceTimersByTimeAsync(0);
      return requests.length;
    };
    expect(await loaded()).toBe(1);

    await vi.advanceTimersByTimeAsync(64_000); // 14:00:04
    expect(await loaded()).toBe(0);
    await vi.advanceTimersByTimeAsync(1_000); // 14:00:05
    expect(await loaded()).toBe(1);
    await vi.advanceTimersByTimeAsync(30 * 60_000); // 14:30:05
    expect(await loaded()).toBe(1);
  });
});
