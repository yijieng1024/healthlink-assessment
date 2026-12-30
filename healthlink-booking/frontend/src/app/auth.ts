import { HttpClient, HttpErrorResponse, HttpInterceptorFn, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { catchError, tap, throwError } from 'rxjs';

const TOKEN_KEY = 'healthlink.token';

@Injectable({ providedIn: 'root' })
export class Auth {
  private http = inject(HttpClient);
  private router = inject(Router);

  get token(): string | null {
    return sessionStorage.getItem(TOKEN_KEY);
  }

  /** True only when the token says itself that its time is up. */
  get expired(): boolean {
    try {
      const payload = this.token!.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
      return JSON.parse(atob(payload)).exp * 1000 <= Date.now();
    } catch {
      return false; // not readable: let the server decide
    }
  }

  login(email: string, password: string) {
    const body = new HttpParams().set('username', email).set('password', password);
    return this.http
      .post<{ access_token: string }>('/api/auth/login', body)
      .pipe(tap((response) => sessionStorage.setItem(TOKEN_KEY, response.access_token)));
  }

  logout(): void {
    sessionStorage.removeItem(TOKEN_KEY);
    void this.router.navigateByUrl('/login');
  }
}

export const authGuard: CanActivateFn = () =>
  inject(Auth).token ? true : inject(Router).parseUrl('/login');

export const authInterceptor: HttpInterceptorFn = (request, next) => {
  const auth = inject(Auth);
  // only our own API ever sees the token
  if (!request.url.startsWith('/api/') || request.url === '/api/auth/login') {
    return next(request);
  }
  const token = auth.token;
  const sent = token
    ? request.clone({ setHeaders: { Authorization: `Bearer ${token}` } })
    : request;
  return next(sent).pipe(
    catchError((error: HttpErrorResponse) => {
      if (error.status === 401) {
        auth.logout();
      }
      return throwError(() => error);
    }),
  );
};
