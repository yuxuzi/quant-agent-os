import { StrictMode } from 'react';
import { renderToString } from 'react-dom/server';
import App from './App';

/** Render the page to HTML at build time, so crawlers and link previews read it without running scripts. */
export function render(): string {
  return renderToString(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
