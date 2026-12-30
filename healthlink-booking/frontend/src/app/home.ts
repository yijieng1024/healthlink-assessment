import { httpResource } from '@angular/common/http';
import {
  Component,
  DestroyRef,
  effect,
  ElementRef,
  inject,
  linkedSignal,
  Resource,
  signal,
  viewChild,
} from '@angular/core';
import { Consultation, Doctor, Patient } from './api';
import { Auth } from './auth';
import { BookingPanel } from './booking-panel';
import { CancelDialog } from './cancel-dialog';
import { formatWhen, initials } from './format';
import { Icon } from './icon';
import { Logo } from './logo';

const HALF_HOUR = 30 * 60_000;
/** A moment after the boundary, in case this clock is a little ahead of the server's. */
const AFTER_BOUNDARY = 5_000;

/** The last loaded value, kept when a later reload fails, so the page stays as it is. */
const lastGood = <T>(resource: Resource<T | undefined>) =>
  linkedSignal<T | undefined, T | undefined>({
    source: () => (resource.hasValue() ? resource.value() : undefined),
    computation: (value, previous) => value ?? previous?.value,
  });

@Component({
  selector: 'app-home',
  imports: [BookingPanel, CancelDialog, Icon, Logo],
  templateUrl: './home.html',
  host: { '(document:visibilitychange)': 'onVisibilityChange()' },
})
export class Home {
  protected auth = inject(Auth);

  protected me = httpResource<Patient>(() => '/api/auth/me');
  protected doctors = httpResource<Doctor[]>(() => '/api/doctors');
  protected consultations = httpResource<Consultation[]>(() => '/api/consultations');
  protected doctorList = lastGood(this.doctors);
  protected consultationList = lastGood(this.consultations);

  /** The open side panel: a new booking, or a new time for `editing`. */
  protected panel = signal<{ doctor: Doctor; editing: Consultation | null } | null>(null);
  protected cancelling = signal<Consultation | null>(null);
  protected success = signal('');
  private banner = viewChild<ElementRef<HTMLElement>>('banner');
  protected readonly initials = initials;
  protected readonly formatWhen = formatWhen;

  constructor() {
    // statuses and availability change on the half hour
    let timer: ReturnType<typeof setTimeout>;
    const schedule = () => {
      const wait = HALF_HOUR - (Date.now() % HALF_HOUR) + AFTER_BOUNDARY;
      timer = setTimeout(() => {
        this.refreshInBackground();
        schedule();
      }, wait);
    };
    schedule();
    inject(DestroyRef).onDestroy(() => clearTimeout(timer));

    // the button that was used may be gone, so move focus to the result
    effect(() => {
      if (this.success()) {
        this.banner()?.nativeElement.focus();
      }
    });
  }

  protected onVisibilityChange(): void {
    if (document.visibilityState === 'visible') {
      this.refreshInBackground();
    }
  }

  /**
   * Nobody asked for this, so it must not take anything away. With an expired login the
   * private list would answer 401 and jump to the login page, losing typed text.
   */
  private refreshInBackground(): void {
    this.doctors.reload();
    if (!this.auth.expired) {
      this.consultations.reload();
    }
  }

  protected book(doctor: Doctor): void {
    this.success.set('');
    this.panel.set({ doctor, editing: null });
  }

  protected changeTime(item: Consultation): void {
    this.success.set('');
    const doctor = this.doctorList()?.find((d) => d.id === item.doctor_id);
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
