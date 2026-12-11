import type { Router } from "vue-router";
import { navigateErpPage } from "./desktopNavigation";

const bridgeQueryKey = "__dsh_erp_bridge";
const desktopOrigin = "dsh-app://app";
let publishCredential: ((accessToken: string | null) => void) | undefined;

function isDshOrigin(origin: string): boolean {
  if (origin === desktopOrigin) return true;
  try {
    const url = new URL(origin);
    return url.origin === origin && ["http:", "https:"].includes(url.protocol);
  } catch {
    return false;
  }
}

/** Publish only the current access token or a sign-out to an initialized DSH panel. */
export function publishDshErpCredential(accessToken: string | null) {
  publishCredential?.(accessToken);
}

/** Bind the ERP iframe to the explicitly configured DSH origin. */
export function installDshErpBridge(
  router: Router,
  configuredOrigins: string | undefined,
  readAccessToken: () => string | null,
): () => void {
  const parent = window.parent;
  if (parent === window) return () => undefined;
  const origins = new Set(
    (configuredOrigins ?? "")
      .split(",")
      .map(origin => origin.trim())
      .filter(origin => origin !== window.location.origin && isDshOrigin(origin)),
  );
  if (!origins.size) return () => undefined;

  const token = new URL(window.location.href).searchParams.get(bridgeQueryKey);
  if (!token || !/^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/iu.test(token))
    return () => undefined;

  const send = (message: Record<string, unknown>, origin: string) =>
    parent.postMessage({ ...message, token }, origin);
  let active = true;
  let connectedOrigin: string | undefined;
  const updateCredential = (accessToken: string | null) => {
    if (connectedOrigin)
      send({ type: "erp:credential", accessToken }, connectedOrigin);
  };
  publishCredential = updateCredential;

  const receive = async (event: MessageEvent<unknown>) => {
    if (
      event.source !== parent ||
      !origins.has(event.origin) ||
      (connectedOrigin && connectedOrigin !== event.origin) ||
      event.data === null ||
      typeof event.data !== "object"
    ) {
      return;
    }
    const row = event.data as Record<string, unknown>;
    if (row.token !== token) return;
    if (row.type === "erp:init") {
      await router.isReady();
      if (!active || (connectedOrigin && connectedOrigin !== event.origin)) return;
      connectedOrigin = event.origin;
      updateCredential(readAccessToken());
      send({ type: "erp:ready" }, connectedOrigin);
    }
    if (
      connectedOrigin &&
      row.type === "erp:navigate" &&
      typeof row.requestId === "string"
    ) {
      const { ok, actualPath, error } = await navigateErpPage(router, row);
      if (!active) return;
      send(
        {
          type: "erp:navigation-result",
          requestId: row.requestId,
          ok,
          actualPath,
          message: error,
        },
        event.origin,
      );
    }
  };

  window.addEventListener("message", receive);
  for (const origin of origins) send({ type: "erp:bootstrap" }, origin);
  return () => {
    updateCredential(null);
    connectedOrigin = undefined;
    active = false;
    if (publishCredential === updateCredential) publishCredential = undefined;
    window.removeEventListener("message", receive);
  };
}
