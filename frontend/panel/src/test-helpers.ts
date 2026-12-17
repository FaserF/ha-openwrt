import { vi } from "vitest";
import type { LitElement } from "lit";
import type { HassLike } from "../../shared/types";

export type Handler = (msg: Record<string, any>) => unknown;

/** A hass whose callWS answers call_service messages with `{response: handler(msg)}`; a thrown value rejects like a WebSocket error. */
export function mockHass(handler: Handler) {
  const callWS = vi.fn(async (msg: Record<string, any>) => {
    const out = handler(msg);
    return msg.return_response ? { context: {}, response: out } : { context: {} };
  });
  return { hass: { callWS } as unknown as HassLike, callWS };
}

export const calls = (callWS: ReturnType<typeof vi.fn>, service: string) =>
  callWS.mock.calls.map(([m]) => m).filter((m) => m.service === service);

/** Let pending promises and a render settle. */
export async function settle(el: LitElement) {
  for (let i = 0; i < 3; i++) {
    await new Promise((r) => setTimeout(r, 0));
    await el.updateComplete;
  }
}

export async function mount<T extends LitElement>(tag: string, props: Record<string, unknown>): Promise<T> {
  const el = document.createElement(tag) as T;
  Object.assign(el, props);
  document.body.append(el);
  await settle(el);
  return el;
}

export const $ = <T extends Element>(el: LitElement, sel: string) => el.shadowRoot!.querySelector<T>(sel);
export const $$ = <T extends Element>(el: LitElement, sel: string) => [...el.shadowRoot!.querySelectorAll<T>(sel)];

export function type(input: HTMLInputElement | HTMLSelectElement, value: string) {
  input.value = value;
  input.dispatchEvent(new Event(input instanceof HTMLSelectElement ? "change" : "input"));
}

export const submit = (form: HTMLFormElement) => form.dispatchEvent(new Event("submit", { cancelable: true }));

export const click = (b: Element | null | undefined) => (b as HTMLElement).click();

/** A promise settled by hand, to hold a call in flight. */
export function defer<T = unknown>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

export const hassOf = (callWS: (msg: Record<string, any>) => unknown) => ({ callWS } as unknown as HassLike);
