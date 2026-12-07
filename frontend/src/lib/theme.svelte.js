// Tracks the device's light/dark setting so charts (drawn on canvas with
// colours read from CSS variables) can rebuild when it changes.
const mq = matchMedia('(prefers-color-scheme: dark)');
export const theme = $state({ dark: mq.matches });
mq.addEventListener('change', (e) => (theme.dark = e.matches));
