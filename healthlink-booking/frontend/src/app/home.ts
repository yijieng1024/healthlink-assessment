import { httpResource } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import { Consultation, Doctor, Patient } from './api';
import { Auth } from './auth';
import { BookingPanel } from './booking-panel';
import { formatWhen, initials } from './format';
import { Icon } from './icon';
import { Logo } from './logo';

@Component({
  selector: 'app-home',
  imports: [BookingPanel, Icon, Logo],
  templateUrl: './home.html',
})
export class Home {
  protected auth = inject(Auth);

  protected me = httpResource<Patient>(() => '/api/auth/me');
  protected doctors = httpResource<Doctor[]>(() => '/api/doctors');
  protected consultations = httpResource<Consultation[]>(() => '/api/consultations');

  protected selected = signal<Doctor | null>(null);
  protected success = signal('');
  protected readonly initials = initials;
  protected readonly formatWhen = formatWhen;

  protected book(doctor: Doctor): void {
    this.success.set('');
    this.selected.set(doctor);
  }

  protected booked(consultation: Consultation): void {
    this.selected.set(null);
    this.success.set(`Booked: ${consultation.doctor_name}, ${formatWhen(consultation.start)}.`);
    this.consultations.reload();
    this.doctors.reload();
  }
}
