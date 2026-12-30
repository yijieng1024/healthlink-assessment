import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { BookingPanel } from './booking-panel';

const FIRST = '2026-03-10T14:00:00+08:00';
const SECOND = '2026-03-10T14:30:00+08:00';
const SLOTS_URL = '/api/doctors/2/slots?date=2026-03-10';

describe('BookingPanel', () => {
  let fixture: ComponentFixture<BookingPanel>;
  let panel: BookingPanel;
  let http: HttpTestingController;
  let page: HTMLElement;

  // lets pending requests and the view catch up
  const settle = async () => {
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
  };

  beforeEach(async () => {
    // jsdom has no modal dialogs
    HTMLDialogElement.prototype.showModal = function () {
      this.setAttribute('open', '');
    };
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(BookingPanel);
    fixture.componentRef.setInput('doctor', {
      id: 2,
      name: 'Dr. Aiman Rashid',
      specialty: 'Family Medicine',
      available_now: true,
      next_available: FIRST,
    });
    panel = fixture.componentInstance;
    page = fixture.nativeElement;
    fixture.detectChanges();
    http.expectOne(SLOTS_URL).flush([FIRST, SECOND]);
    await settle();
  });

  const submit = () => {
    page.querySelector('form')!.dispatchEvent(new Event('submit'));
    fixture.detectChanges();
  };

  it('preselects the first free time', () => {
    expect(panel.form.controls.start.value).toBe(FIRST);
  });

  it('requires a reason that is not only spaces', () => {
    panel.form.controls.reason.setValue('   ');
    submit();

    http.expectNone('/api/consultations');
    expect(page.textContent).toContain('Tell the doctor why you are visiting.');
  });

  it('requires a time and limits the reason to 500 characters', () => {
    panel.form.patchValue({ start: '', reason: 'x'.repeat(501) });
    submit();

    http.expectNone('/api/consultations');
    expect(panel.form.controls.start.invalid).toBe(true);
    expect(panel.form.controls.reason.hasError('maxlength')).toBe(true);
  });

  it('counts the characters typed', async () => {
    panel.form.controls.reason.setValue('Sore throat');
    await settle();
    fixture.componentRef.changeDetectorRef.markForCheck();
    fixture.detectChanges();

    expect(page.querySelector('.count')!.textContent).toBe('11/500');
  });

  it('sends one request even when submitted twice', () => {
    panel.form.controls.reason.setValue('  Sore throat  ');
    submit();
    submit();

    const request = http.expectOne('/api/consultations');
    expect(request.request.body).toEqual({
      doctor_id: 2,
      start: FIRST,
      type: 'chat',
      reason: 'Sore throat',
    });
  });

  it('lets Esc through unless a booking is being sent', () => {
    const escape = () => {
      const event = new KeyboardEvent('keydown', { key: 'Escape', cancelable: true });
      page.querySelector('dialog')!.dispatchEvent(event);
      return event.defaultPrevented;
    };

    expect(escape()).toBe(false);
    panel.busy.set(true);
    expect(escape()).toBe(true);
  });

  it('on 409 explains, reloads the times and keeps the reason', async () => {
    const booked = vi.fn();
    panel.booked.subscribe(booked);
    panel.form.controls.reason.setValue('Sore throat');
    submit();

    http
      .expectOne('/api/consultations')
      .flush(
        { detail: 'Someone else just booked this doctor at this time.' },
        { status: 409, statusText: 'Conflict' },
      );
    await settle();
    http.expectOne(SLOTS_URL).flush([SECOND]);
    await settle();

    expect(page.textContent).toContain('Someone else just booked this doctor at this time.');
    expect(panel.form.controls.reason.value).toBe('Sore throat');
    expect(panel.form.controls.start.value).toBe('');
    expect(page.querySelector(`option[value="${FIRST}"]`)).toBeNull();
    expect(page.querySelector(`option[value="${SECOND}"]`)).not.toBeNull();
    expect(booked).not.toHaveBeenCalled();
  });
});

describe('BookingPanel changing a time', () => {
  const URL = '/api/doctors/2/slots?date=2026-03-10';
  let fixture: ComponentFixture<BookingPanel>;
  let http: HttpTestingController;
  let page: HTMLElement;

  const settle = async () => {
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
  };
  const submit = () => {
    page.querySelector('form')!.dispatchEvent(new Event('submit'));
    fixture.detectChanges();
  };

  beforeEach(async () => {
    HTMLDialogElement.prototype.showModal = function () {
      this.setAttribute('open', '');
    };
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(BookingPanel);
    fixture.componentRef.setInput('doctor', {
      id: 2,
      name: 'Dr. Aiman Rashid',
      specialty: 'Family Medicine',
      available_now: false,
      next_available: null,
    });
    fixture.componentRef.setInput('editing', { id: 7, start: FIRST, type: 'chat', reason: 'Flu' });
    page = fixture.nativeElement;
    fixture.detectChanges();
    http.expectOne(URL).flush([SECOND]); // the date of the booking is shown first
    await settle();
  });

  const choose = (value: string) => {
    const select = page.querySelector<HTMLSelectElement>('select[formcontrolname="start"]')!;
    select.value = [...select.options].find((o) => o.textContent!.trim() === value)!.value;
    select.dispatchEvent(new Event('change'));
  };

  it('does not choose a time for the patient', () => {
    submit();

    http.expectNone('/api/consultations/7');
    expect(page.textContent).toContain('Choose a time.');
  });

  it('sends only the new time', () => {
    choose('2:30 PM');
    submit();

    const request = http.expectOne('/api/consultations/7');
    expect(request.request.method).toBe('PATCH');
    expect(request.request.body).toEqual({ start: SECOND });
  });

  it('on 409 explains and reloads the times', async () => {
    choose('2:30 PM');
    submit();

    http
      .expectOne('/api/consultations/7')
      .flush(
        { detail: 'Someone else just booked this doctor at this time.' },
        { status: 409, statusText: 'Conflict' },
      );
    await settle();
    http.expectOne(URL).flush([]);
    await settle();

    expect(page.textContent).toContain('Someone else just booked this doctor at this time.');
    expect(page.textContent).toContain('No free times on this day.');
    expect(fixture.componentInstance.form.controls.start.value).toBe('');
  });
});
