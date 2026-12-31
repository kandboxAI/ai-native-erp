const PROMPT_KEY = "hq-default-password-prompt";

export function noteDefaultPasswordPrompt(needed: boolean) {
  if (needed) sessionStorage.setItem(PROMPT_KEY, "1");
  else sessionStorage.removeItem(PROMPT_KEY);
}

export function hasDefaultPasswordPrompt() {
  return sessionStorage.getItem(PROMPT_KEY) === "1";
}

export function clearDefaultPasswordPrompt() {
  sessionStorage.removeItem(PROMPT_KEY);
}
