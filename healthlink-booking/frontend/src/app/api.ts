export interface Doctor {
  id: number;
  name: string;
  specialty: string;
  available_now: boolean;
  next_available: string | null;
}

export interface Consultation {
  id: number;
  doctor_id: number;
  doctor_name: string;
  specialty: string;
  start: string;
  type: 'chat' | 'video';
  reason: string;
  status: 'Scheduled' | 'Ongoing' | 'Completed' | 'Cancelled';
}

export interface Patient {
  id: number;
  name: string;
  email: string;
}
