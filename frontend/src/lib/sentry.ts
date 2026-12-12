import * as Sentry from "@sentry/react";

let enabled = false;

/** Drops the query string and fragment (they can carry magic-link tokens). */
export function scrubUrl(url: string): string {
  const cut = url.search(/[?#]/);
  return cut === -1 ? url : url.slice(0, cut);
}

export function scrubEvent(event: Sentry.ErrorEvent): Sentry.ErrorEvent {
  if (event.request) {
    if (event.request.url) event.request.url = scrubUrl(event.request.url);
    delete event.request.query_string;
  }
  return event;
}

export function scrubBreadcrumb(breadcrumb: Sentry.Breadcrumb): Sentry.Breadcrumb {
  const data = breadcrumb.data;
  if (data) {
    for (const key of ["url", "from", "to"]) {
      const value: unknown = data[key];
      if (typeof value === "string") data[key] = scrubUrl(value);
    }
  }
  return breadcrumb;
}

/** Initialises Sentry only when a DSN is configured. */
export function initSentry(): void {
  const dsn = import.meta.env.VITE_SENTRY_DSN;
  if (!dsn) return;
  Sentry.init({
    dsn,
    environment: import.meta.env.MODE,
    // Sentry 11 replaced sendDefaultPii with dataCollection: collect no PII by default.
    dataCollection: {
      userInfo: false,
      cookies: false,
      httpHeaders: false,
      httpBodies: [],
      urlQueryParams: false,
    },
    beforeSend: scrubEvent,
    beforeBreadcrumb: scrubBreadcrumb,
  });
  enabled = true;
}

/** Reports an error to Sentry, but only when initSentry() actually ran. */
export function reportError(err: unknown, info?: Record<string, unknown>): void {
  if (!enabled) return;
  Sentry.captureException(err, info ? { extra: info } : undefined);
}
