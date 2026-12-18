import { describe, expect, it } from "vitest";
import { freshness } from "./fixtures";
import { backoffMs, MarketConnection, SILENCE_MS, type SocketLike } from "./connection";

class FakeSocket implements SocketLike {
  onopen: SocketLike["onopen"] = null;
  onmessage: SocketLike["onmessage"] = null;
  onclose: SocketLike["onclose"] = null;
  onerror: SocketLike["onerror"] = null;
  closed: number | undefined | null = null;
  close(code?: number) {
    this.closed = code;
  }
  open() {
    this.onopen?.(new Event("open"));
  }
  send(data: unknown) {
    this.onmessage?.({ data: JSON.stringify(data) } as MessageEvent);
  }
  drop() {
    this.onclose?.({} as CloseEvent);
  }
}

class FakeClock {
  time = 0;
  private timers = new Map<number, { at: number; fn: () => void }>();
  private next = 1;
  now = () => this.time;
  setTimeout = (fn: () => void, ms: number) => {
    const id = this.next++;
    this.timers.set(id, { at: this.time + ms, fn });
    return id;
  };
  clearTimeout = (id: unknown) => void this.timers.delete(id as number);
  advance(ms: number) {
    const end = this.time + ms;
    for (;;) {
      const due = [...this.timers.entries()].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
      if (!due) break;
      this.timers.delete(due[0]);
      this.time = due[1].at;
      due[1].fn();
    }
    this.time = end;
  }
}

function setup() {
  const sockets: FakeSocket[] = [];
  const log: string[] = [];
  const clock = new FakeClock();
  const connection = new MarketConnection(
    "ws://test/ws/market",
    () => {
      const s = new FakeSocket();
      sockets.push(s);
      return s;
    },
    {
      onMessage: (m) => log.push(`message ${m.type}`),
      onOpen: () => log.push("open"),
      onConnecting: (attempt) => log.push(`connecting ${attempt}`),
      onLost: (info) => log.push(`lost ${info.attempt} retry in ${info.retryAt - clock.time}`),
    },
    clock,
  );
  connection.start();
  return { sockets, log, clock, connection };
}

describe("Scenario: the stream drops", () => {
  it("reconnects by itself with backoff, and reloads the history when back", () => {
    const { sockets, log, clock } = setup();
    sockets[0]!.open();
    sockets[0]!.send(freshness());
    sockets[0]!.drop();
    expect(log).toEqual(["connecting 0", "open", "message freshness", "lost 1 retry in 1000"]);
    clock.advance(1000);
    expect(sockets).toHaveLength(2);
    sockets[1]!.drop(); // still down
    expect(log.at(-1)).toBe("lost 2 retry in 2000");
    clock.advance(2000);
    sockets[2]!.open();
    expect(log.slice(-2)).toEqual(["connecting 2", "open"]); // open: the page reloads its history
    sockets[2]!.drop();
    expect(log.at(-1)).toBe("lost 1 retry in 1000"); // the backoff starts over
  });

  it("drops a link that went silent", () => {
    const { sockets, log, clock } = setup();
    sockets[0]!.open();
    clock.advance(SILENCE_MS - 1);
    sockets[0]!.send(freshness()); // a message resets the watch
    clock.advance(SILENCE_MS - 1);
    expect(log.at(-1)).toBe("message freshness");
    clock.advance(1);
    expect(sockets[0]!.closed).toBe(4001);
    expect(log.at(-1)).toBe("lost 1 retry in 1000");
  });

  it("refuses a schema version it does not know and shows the stream as lost", () => {
    const { sockets, log } = setup();
    sockets[0]!.open();
    sockets[0]!.send({ ...freshness(), v: 2 });
    expect(sockets[0]!.closed).toBe(4000);
    expect(log.at(-1)).toBe("lost 1 retry in 1000");
  });

  it("stops for good when the page closes", () => {
    const { sockets, clock, connection } = setup();
    connection.stop();
    sockets[0]!.drop();
    clock.advance(60_000);
    expect(sockets).toHaveLength(1);
  });
});

it("backs off 1, 2, 4... seconds, at most 30", () => {
  expect([1, 2, 3, 4, 5, 6, 10].map(backoffMs)).toEqual([1000, 2000, 4000, 8000, 16000, 30000, 30000]);
});
