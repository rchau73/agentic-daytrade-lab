// The page's links to `WS /ws/market` and `WS /ws/flow`: each reconnects by itself with
// backoff, and drops a link that went silent (the server sends something every second on both,
// so 5 s of nothing is a dead link, as happens on a phone that changed network).
import type { MarketMessage } from "../schema";
import { parseMessage } from "./messages";

export interface SocketLike {
  onopen: ((event: Event) => void) | null;
  onmessage: ((event: MessageEvent) => void) | null;
  onclose: ((event: CloseEvent) => void) | null;
  onerror: ((event: Event) => void) | null;
  close(code?: number, reason?: string): void;
}

/** What a stream's parser makes of one message. */
export type ParsedAs<M> =
  | { ok: true; message: M }
  | { ok: false; reason: "version" | "malformed" | "unknown-type"; detail: string };

export interface ConnectionEvents<M = MarketMessage> {
  onMessage(message: M, receivedAt: number): void;
  /** The link is up: load the history again, since messages may have been missed. */
  onOpen(): void;
  onConnecting(attempt: number): void;
  onLost(info: { attempt: number; retryAt: number; lostAt: number; refused: string | null }): void;
}

export interface Clock {
  now(): number;
  setTimeout(fn: () => void, ms: number): unknown;
  clearTimeout(id: unknown): void;
}

export const SILENCE_MS = 5000;
export const MAX_BACKOFF_MS = 30_000;

/** 1 s, 2 s, 4 s... at most 30 s: the wait before attempt `attempt` (from 1). */
export function backoffMs(attempt: number): number {
  return Math.min(MAX_BACKOFF_MS, 1000 * 2 ** Math.max(0, attempt - 1));
}

/** One stream's link; `parse` reads its messages. */
export class StreamConnection<M> {
  private socket: SocketLike | null = null;
  private retry: unknown = null;
  private silence: unknown = null;
  private attempt = 0;
  private lostAt: number | null = null;
  private refused: string | null = null;
  private stopped = false;

  constructor(
    private readonly url: string,
    private readonly create: (url: string) => SocketLike,
    private readonly events: ConnectionEvents<M>,
    private readonly clock: Clock,
    private readonly parse: (text: string) => ParsedAs<M>,
    /** No message for this long: the link is dead. `/ws/account` sends every 5 s, so it waits
     * longer than the other streams. */
    private readonly silenceMs: number = SILENCE_MS,
  ) {}

  start(): void {
    this.stopped = false;
    this.open();
  }

  stop(): void {
    this.stopped = true;
    this.clock.clearTimeout(this.retry);
    this.clock.clearTimeout(this.silence);
    this.socket?.close(1000);
    this.socket = null;
  }

  private open(): void {
    this.events.onConnecting(this.attempt);
    const socket = this.create(this.url);
    this.socket = socket;
    socket.onopen = () => {
      this.attempt = 0;
      this.lostAt = null;
      this.refused = null;
      this.watch();
      this.events.onOpen();
    };
    socket.onmessage = (event) => {
      if (socket !== this.socket) return;
      this.watch();
      const parsed = this.parse(typeof event.data === "string" ? event.data : "");
      if (parsed.ok) {
        this.events.onMessage(parsed.message, this.clock.now());
      } else if (parsed.reason === "version") {
        this.refused = parsed.detail;
        this.drop(socket, 4000, "unknown schema version");
      }
    };
    socket.onerror = () => this.drop(socket);
    socket.onclose = () => this.drop(socket);
  }

  /** The socket is gone (closed, failed, silent or refused): schedule the next attempt. A
   * browser can take long to report a dead link closed, so this does not wait for it. */
  private drop(socket: SocketLike, code?: number, reason?: string): void {
    if (socket !== this.socket || this.stopped) return;
    this.socket = null;
    socket.close(code, reason);
    this.clock.clearTimeout(this.silence);
    this.attempt += 1;
    this.lostAt ??= this.clock.now();
    const wait = backoffMs(this.attempt);
    this.events.onLost({
      attempt: this.attempt,
      retryAt: this.clock.now() + wait,
      lostAt: this.lostAt,
      refused: this.refused,
    });
    this.retry = this.clock.setTimeout(() => this.open(), wait);
  }

  private watch(): void {
    this.clock.clearTimeout(this.silence);
    const socket = this.socket;
    this.silence = this.clock.setTimeout(() => {
      if (socket) this.drop(socket, 4001, "silent");
    }, this.silenceMs);
  }
}

/** The link to `WS /ws/market`. */
export class MarketConnection extends StreamConnection<MarketMessage> {
  constructor(
    url: string,
    create: (url: string) => SocketLike,
    events: ConnectionEvents<MarketMessage>,
    clock: Clock,
  ) {
    super(url, create, events, clock, parseMessage);
  }
}
