// Single source of truth for navigation (unit-tested without a browser: frontend/tests/nav.test.mjs).
export const SIDEBAR_ORDER = [
  { to: '/', label: 'Home' },
  { to: '/files', label: 'Documents' },
  { to: '/ask', label: 'Ask Assistant' },
  { to: '/meetings', label: 'Meetings' },
  { to: '/search', label: 'Search' },
  { to: '/settings', label: 'Settings' },
]
