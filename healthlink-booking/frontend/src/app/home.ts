import { httpResource } from '@angular/common/http';
import { Component, effect, ElementRef, inject, signal, viewChild } from '@angular/core';
import { Consultation, Doctor, Patient } from './api';
import { Auth } from './auth';
import { BookingPanel } from './booking-panel';
import { CancelDialog } from './cancel-dialog';
import { formatWhen, initials } from './format';
import { Icon } from './icon';
import { Logo } from './logo';

@Component({
  selector: 'app-home',
  imports: [BookingPanel, CancelDialog, Icon, Logo],
  templateUrl: './home.html',
})
export class Home {
  protected auth = inject(Auth);

  protected me = httpResource<Patient>(() => '/api/auth/me');
  protected doctors = httpResource<Doctor[]>(() => '/api/doctors');
  protected consultations = httpResource<Consultation[]>(() => '/api/consultations');

  /** The open side panel: a new booking, or a new time for `editing`. */
  protected panel = signal<{ doctor: Doctor; editing: Consultation | null } | null>(null);
  protected cancelling = signal<Consultation | null>(null);
  protected success = signal('');
  private banner = viewChild<ElementRef<HTMLElement>>('banner');
  protected readonly initials = initials;
  protected readonly formatWhen = formatWhen;

  constructor() {
    // the button that was used may be gone, so move focus to the result
    effect(() => {
      if (this.success()) {
        this.banner()?.nativeElement.focus();
      }
    });
  }

  protected book(doctor: Doctor): void {
    this.success.set('');
    this.panel.set({ doctor, editing: null });
  }

  protected changeTime(item: Consultation): void {
    this.success.set('');
    const doctor = this.doctors.hasValue()
      ? this.doctors.value().find((d) => d.id === item.doctor_id)
      : undefined;
    this.panel.set({
      doctor: doctor ?? {
        id: item.doctor_id,
        name: item.doctor_name,
        specialty: item.specialty,
        available_now: false,
        next_available: null,
      },
      editing: item,
    });
  }

  /** The server has the last word; this only decides which buttons to show. */
  protected canChange(item: Consultation): boolean {
    return item.status === 'Scheduled' && new Date(item.start).getTime() > Date.now();
  }

  protected saved(consultation: Consultation): void {
    const what = this.panel()?.editing ? 'Time changed' : 'Booked';
    this.panel.set(null);
    this.done(what, consultation);
  }

  protected cancelled(consultation: Consultation): void {
    this.cancelling.set(null);
    this.done('Cancelled', consultation);
  }

  protected refresh(): void {
    this.consultations.reload();
    this.doctors.reload();
  }

  private done(what: string, consultation: Consultation): void {
    this.success.set(`${what}: ${consultation.doctor_name}, ${formatWhen(consultation.start)}.`);
    this.refresh();
  }
}
