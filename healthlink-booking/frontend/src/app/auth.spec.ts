import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router, UrlTree } from '@angular/router';
import { authGuard, authInterceptor } from './auth';

const runGuard = () => TestBed.runInInjectionContext(() => authGuard({} as never, {} as never));

describe('auth', () => {
  beforeEach(() => {
    sessionStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
  });

  const send = (url: string) => {
    TestBed.inject(HttpClient)
      .get(url)
      .subscribe({ error: () => undefined });
    return TestBed.inject(HttpTestingController).expectOne(url);
  };
  const unauthorized = { status: 401, statusText: 'Unauthorized' };

  it('guard sends a visitor without a token to the login page', () => {
    const result = runGuard() as UrlTree;

    expect(TestBed.inject(Router).serializeUrl(result)).toBe('/login');
  });

  it('guard lets a logged in patient through', () => {
    sessionStorage.setItem('healthlink.token', 'abc');

    expect(runGuard()).toBe(true);
  });

  it('interceptor adds the token to API calls only', () => {
    sessionStorage.setItem('healthlink.token', 'abc');

    expect(send('/api/consultations').request.headers.get('Authorization')).toBe('Bearer abc');
    expect(send('https://other.example/x').request.headers.has('Authorization')).toBe(false);
  });

  it('interceptor logs out and returns to login on 401', () => {
    sessionStorage.setItem('healthlink.token', 'abc');

    send('/api/consultations').flush({}, unauthorized);

    expect(sessionStorage.getItem('healthlink.token')).toBeNull();
    expect(TestBed.inject(Router).navigateByUrl).toHaveBeenCalledWith('/login');
  });

  it('interceptor leaves a failed login on the login page', () => {
    send('/api/auth/login').flush({}, unauthorized);

    expect(TestBed.inject(Router).navigateByUrl).not.toHaveBeenCalled();
  });
});
