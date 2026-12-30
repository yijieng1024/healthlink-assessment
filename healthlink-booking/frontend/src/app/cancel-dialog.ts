import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import {
  afterNextRender,
  Component,
  ElementRef,
  inject,
  input,
  output,
  signal,
  viewChild,
} from '@angular/core';
import { Consultation } from './api';
import { formatWhen } from './format';

@Component({
  selector: 'app-cancel-dialog',
  template: `
    <dialog
      #dialog
      class="confirm"
      aria-labelledby="confirm-title"
      (close)="closed.emit()"
      (keydown.escape)="holdWhileBusy($event)"
    >
      <h2 id="confirm-title">Cancel this consultation?</h2>
      <dl>
        <dt>Doctor</dt>
        <dd>{{ consultation().doctor_name }}</dd>
        <dt>Date and time</dt>
        <dd>{{ formatWhen(consultation().start) }}</dd>
      </dl>
      @if (error()) {
        <p class="error banner-error" role="alert">{{ error() }}</p>
      }
      <div class="actions">
        <button class="secondary keep" type="button" [disabled]="busy()" (click)="close()">
          Keep booking
        </button>
        <button
          class="primary danger"
          type="button"
          [disabled]="busy() || stale()"
          (click)="confirm()"
        >
          {{ busy() ? 'Cancelling…' : 'Cancel booking' }}
        </button>
      </div>
    </dialog>
  `,
})
export class CancelDialog {
  consultation = input.required<Consultation>();
  cancelled = output<Consultation>();
  closed = output<void>();
  /** Fired on a 409: the list on the page is out of date. */
  conflict = output<void>();

  private http = inject(HttpClient);
  private dialog = viewChild.required<ElementRef<HTMLDialogElement>>('dialog');

  protected readonly formatWhen = formatWhen;
  busy = signal(false);
  protected stale = signal(false);
  protected error = signal('');

  constructor() {
    afterNextRender(() => {
      const dialog = this.dialog().nativeElement;
      dialog.showModal();
      // the safe choice gets the focus, so Enter does not cancel by accident
      dialog.querySelector<HTMLButtonElement>('.keep')!.focus();
    });
  }

  holdWhileBusy(event: Event): void {
    if (this.busy()) {
      event.preventDefault();
    }
  }

  close(): void {
    this.dialog().nativeElement.close();
  }

  confirm(): void {
    if (this.busy()) {
      return;
    }
    this.busy.set(true);
    this.error.set('');
    this.http
      .post<Consultation>(`/api/consultations/${this.consultation().id}/cancel`, null)
      .subscribe({
        next: (consultation) => this.cancelled.emit(consultation),
        error: (response: HttpErrorResponse) => {
          this.busy.set(false);
          const detail = response.error?.detail;
          this.error.set(
            typeof detail === 'string' ? detail : 'Could not cancel. Please try again.',
          );
          if (response.status === 409) {
            this.stale.set(true);
            this.conflict.emit();
          }
        },
      });
  }
}
