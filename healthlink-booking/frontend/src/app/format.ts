// Everything is shown in clinic time, whatever the browser's time zone is.
const timeZone = 'Asia/Kuala_Lumpur';

const dayKeyFormat = new Intl.DateTimeFormat('en-CA', { timeZone });
const dateFormat = new Intl.DateTimeFormat('en-GB', {
  timeZone,
  day: '2-digit',
  month: 'short',
  year: 'numeric',
});
const shortDateFormat = new Intl.DateTimeFormat('en-GB', {
  timeZone,
  weekday: 'short',
  day: '2-digit',
  month: 'short',
});
const timeFormat = new Intl.DateTimeFormat('en-US', {
  timeZone,
  hour: 'numeric',
  minute: '2-digit',
});

/** YYYY-MM-DD in clinic time. */
export const dayKey = (value: Date | string) => dayKeyFormat.format(new Date(value));

export const formatTime = (value: string) => timeFormat.format(new Date(value));

export function formatWhen(value: string): string {
  // Malaysia has no daylight saving, so tomorrow is always 24 hours ahead
  const names = new Map([
    [dayKey(new Date()), 'Today'],
    [dayKey(new Date(Date.now() + 86_400_000)), 'Tomorrow'],
  ]);
  const day = names.get(dayKey(value)) ?? dateFormat.format(new Date(value));
  return `${day}, ${formatTime(value)}`;
}

/** Today plus the next 6 days. */
export function bookingDays(now = new Date()): { value: string; label: string }[] {
  return Array.from({ length: 7 }, (_, offset) => {
    const date = new Date(now.getTime() + offset * 86_400_000);
    const label = shortDateFormat.format(date);
    const today = `Today, ${label.replace(/^\w+,? /, '')}`;
    return { value: dayKey(date), label: offset === 0 ? today : label };
  });
}

export function initials(name: string): string {
  const words = name.replace(/^Dr\.\s*/, '').split(/\s+/);
  const letters =
    words.length > 1 ? words[0][0] + words[words.length - 1][0] : words[0].slice(0, 2);
  return letters.toUpperCase();
}
