import { HttpErrorResponse } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router } from '@angular/router';
import { Auth } from './auth';
import { Logo } from './logo';

@Component({
  selector: 'app-login',
  imports: [ReactiveFormsModule, Logo],
  template: `
    <main class="login">
      <form class="card" [formGroup]="form" (ngSubmit)="submit()" novalidate>
        <app-logo />
        <h1>Log in</h1>
        <p class="muted">Chat or video call with a licensed doctor.</p>

        <label for="email">Email</label>
        <input id="email" type="email" formControlName="email" autocomplete="username" />
        <label for="password">Password</label>
        <input
          id="password"
          type="password"
          formControlName="password"
          autocomplete="current-password"
        />

        @if (error()) {
          <p class="error" role="alert">{{ error() }}</p>
        }
        <button class="primary wide" type="submit" [disabled]="busy()">
          {{ busy() ? 'Logging in…' : 'Log in' }}
        </button>

        <p class="hint">
          Demo login: <strong>john&#64;example.com</strong> / <strong>demo1234</strong><br />
          Second patient: <strong>mei&#64;example.com</strong>, same password.
        </p>
      </form>
    </main>
  `,
})
export class Login {
  private auth = inject(Auth);
  private router = inject(Router);

  protected form = inject(NonNullableFormBuilder).group({
    email: ['', Validators.required],
    password: ['', Validators.required],
  });
  protected busy = signal(false);
  protected error = signal('');

  protected submit(): void {
    if (this.busy()) {
      return;
    }
    if (this.form.invalid) {
      this.error.set('Enter your email and password.');
      return;
    }
    const { email, password } = this.form.getRawValue();
    this.busy.set(true);
    this.error.set('');
    this.auth.login(email, password).subscribe({
      next: () => void this.router.navigateByUrl('/'),
      error: (response: HttpErrorResponse) => {
        this.busy.set(false);
        this.error.set(
          response.status === 401
            ? 'Wrong email or password.'
            : 'Could not reach the server. Please try again.',
        );
      },
    });
  }
}
