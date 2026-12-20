// A save that waits for the owner to stop (#218): the zoom and the layout are written to
// localStorage once things have been quiet for a moment, not on every wheel step or arrow key.

/** Calls `fn` once things have been quiet for `ms`; `flush` runs a pending call now. */
export function debounce(
  fn: () => void,
  ms: number,
  timers: { set: (fn: () => void, ms: number) => unknown; clear: (id: unknown) => void } = {
    set: (f, t) => setTimeout(f, t),
    clear: (id) => clearTimeout(id as ReturnType<typeof setTimeout>),
  },
): { call: () => void; cancel: () => void; flush: () => void } {
  let id: unknown = null;
  const cancel = () => {
    if (id !== null) timers.clear(id);
    id = null;
  };
  return {
    call: () => {
      cancel();
      id = timers.set(() => {
        id = null;
        fn();
      }, ms);
    },
    cancel,
    flush: () => {
      if (id === null) return;
      cancel();
      fn();
    },
  };
}

/** `write(value)` for the last value given, once things have been quiet for `ms`. */
export function debouncedSave<T>(
  write: (value: T) => void,
  ms: number,
): { save: (value: T) => void; cancel: () => void; flush: () => void } {
  let latest: { value: T } | null = null;
  const timer = debounce(() => {
    if (latest) write(latest.value);
    latest = null;
  }, ms);
  return {
    save: (value) => {
      latest = { value };
      timer.call();
    },
    cancel: () => {
      latest = null;
      timer.cancel();
    },
    flush: timer.flush,
  };
}
