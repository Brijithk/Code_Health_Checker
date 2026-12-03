/**
 * Defence in depth for AI answers shown in the browser. The backend already
 * keeps secret-looking files and chunks away from the model; this also masks
 * anything credential-shaped that appears in the reply text, so a value is never
 * displayed even if the model repeats one. Heuristic: it can miss values.
 */
export const REDACTED = '[REDACTED]'

const TOKEN_FORMATS = [
  /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/g,
  /\bgh[pousr]_[A-Za-z0-9]{36,}\b/g,
  /\bxox[baprs]-[A-Za-z0-9-]{10,}\b/g,
  /-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY(?: BLOCK)?-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|$)/g,
]

// name = "value", name: 'value', "name": "value" where the name looks like a credential.
const ASSIGNMENT =
  /([\w.-]*(?:password|passwd|pwd|secret|api[_-]?key|token|private[_-]?key)[\w.-]*["']?\s*[:=]\s*)(["'])([^"'\n]{8,})\2/gi

export function redactSecrets(text: string): string {
  let out = text
  for (const re of TOKEN_FORMATS) out = out.replace(re, REDACTED)
  return out.replace(ASSIGNMENT, (_m, lead: string, quote: string) => `${lead}${quote}${REDACTED}${quote}`)
}
