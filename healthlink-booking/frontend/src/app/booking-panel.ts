import { HttpClient, HttpErrorResponse, httpResource } from '@angular/common/http';
import {
  afterNextRender,
  Component,
  effect,
  ElementRef,
  inject,
  input,
  linkedSignal,
  output,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import {
  AbstractControl,
  NonNullableFormBuilder,
  ReactiveFormsModule,
  Validators,
} from '@angular/forms';
import { Consultation, Doctor } from './api';
import { bookingDays, dayKey, formatTime, initials } from './format';
import { Icon } from './icon';

export const REASON_LIMIT = 500;

/** The backend trims the reason, so only spaces counts as empty. */
export const notBlank = (control: AbstractControl<string>) =>
  control.value.trim() ? null : { required: true };

@Component({
  selector: 'app-booking-panel',
  imports: [ReactiveFormsModule, Icon],
  templateUrl: './booking-panel.html',
})
export class BookingPanel {
  doctor = input.required<Doctor>();
  booked = output<Consultation>();
  closed = output<void>();
  /** Fired on a 409 so the page can refresh doctor availability. */
  conflict = output<void>();

  private http = inject(HttpClient);
  private dialog = viewChild.required<ElementRef<HTMLDialogElement>>('dialog');

  protected readonly limit = REASON_LIMIT;
  protected readonly days = bookingDays();
  protected readonly initials = initials;
  protected readonly formatTime = formatTime;
  protected readonly types = [
    {
      value: 'chat',
      icon: 'chat',
      title: 'Chat',
      text: 'Text-based consultation (usually faster)',
    },
    {
      value: 'video',
      icon: 'video',
      title: 'Video Call',
      text: 'Face-to-face consultation (via video)',
    },
  ] as const;

  form = inject(NonNullableFormBuilder).group({
    type: ['chat' as Consultation['type']],
    start: ['', Validators.required],
    reason: ['', [notBlank, Validators.maxLength(REASON_LIMIT)]],
  });

  date = linkedSignal(() => dayKey(this.doctor().next_available ?? new Date()));
  slots = httpResource<string[]>(
    () => `/api/doctors/${this.doctor().id}/slots?date=${this.date()}`,
  );
  busy = signal(false);
  submitted = signal(false);
  error = signal('');
  private preselect = true;

  constructor() {
    afterNextRender(() => this.dialog().nativeElement.showModal());

    // pick the first free time once for each date the patient looks at
    effect(() => {
      const first = this.slots.hasValue() ? this.slots.value()[0] : undefined;
      untracked(() => {
        if (first && this.preselect) {
          this.preselect = false;
          this.form.controls.start.setValue(first);
        }
      });
    });
  }

  changeDate(date: string): void {
    this.preselect = true;
    this.form.controls.start.setValue('');
    this.date.set(date);
  }

  /** Esc closes the dialog natively, except while a booking is being sent. */
  holdWhileBusy(event: Event): void {
    if (this.busy()) {
      event.preventDefault();
    }
  }

  close(): void {
    this.dialog().nativeElement.close();
  }

  submit(): void {
    if (this.busy()) {
      return;
    }
    this.submitted.set(true);
    this.error.set('');
    if (this.form.invalid) {
      return;
    }
    const { type, start, reason } = this.form.getRawValue();
    this.busy.set(true);
    this.http
      .post<Consultation>('/api/consultations', {
        doctor_id: this.doctor().id,
        start,
        type,
        reason: reason.trim(),
      })
      .subscribe({
        next: (consultation) => this.booked.emit(consultation),
        error: (response: HttpErrorResponse) => this.fail(response),
      });
  }

  private fail(response: HttpErrorResponse): void {
    this.busy.set(false);
    const detail = response.error?.detail;
    this.error.set(
      typeof detail === 'string' ? detail : 'Could not book the consultation. Please try again.',
    );
    // the chosen time is taken or has passed: ask for another, keep the reason
    if (response.status === 409 || response.status === 422) {
      this.form.controls.start.setValue('');
      this.submitted.set(false);
      this.slots.reload();
      this.conflict.emit();
    }
  }
}
