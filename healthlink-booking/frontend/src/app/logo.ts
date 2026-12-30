import { Component } from '@angular/core';

@Component({
  selector: 'app-logo',
  template: `<svg viewBox="0 0 32 32" aria-hidden="true">
      <path
        fill="#0d9488"
        d="M16 29C7 22 2 17 2 11a7.5 7.5 0 0 1 14-3.7A7.5 7.5 0 0 1 30 11c0 6-5 11-14 18z"
      />
      <path fill="none" stroke="#fff" stroke-width="2.4" d="M5 16h6l3-6 4 11 3-5h6" />
    </svg>
    <span>HealthLink</span>`,
  host: { class: 'logo' },
})
export class Logo {}
