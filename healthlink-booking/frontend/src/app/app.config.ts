import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { ApplicationConfig, provideBrowserGlobalErrorListeners } from '@angular/core';
import { provideRouter, Routes } from '@angular/router';
import { authGuard, authInterceptor } from './auth';
import { Home } from './home';
import { Login } from './login';

export const routes: Routes = [
  { path: 'login', component: Login, title: 'Log in · HealthLink' },
  { path: '', component: Home, canActivate: [authGuard], title: 'HealthLink' },
  { path: '**', redirectTo: '' },
];

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideRouter(routes),
    provideHttpClient(withInterceptors([authInterceptor])),
  ],
};
