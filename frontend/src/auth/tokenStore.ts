// Prototype token storage: sessionStorage.
//  - cleared when the tab closes (unlike localStorage)
//  - not sent automatically with requests (unlike cookies, so no CSRF exposure)
// Trade-off: any XSS on this origin could read it. Production should prefer
// an HttpOnly, SameSite cookie issued by the backend plus a strict CSP.
const KEY = 'chc_token'

export const tokenStore = {
  get: () => sessionStorage.getItem(KEY),
  set: (token: string) => sessionStorage.setItem(KEY, token),
  clear: () => sessionStorage.removeItem(KEY),
}
