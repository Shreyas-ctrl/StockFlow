import "@testing-library/jest-dom/vitest";

// jsdom's localStorage shim is unreliable in this Node version
// (reads/writes can silently fail). Always substitute a small in-memory
// implementation so token handling works consistently in tests.
const memory = new Map<string, string>();

try {
  Object.defineProperty(window, "localStorage", {
    value: {
      getItem: (key: string) => (memory.has(key) ? (memory.get(key) as string) : null),
      setItem: (key: string, value: string) => {
        memory.set(key, value);
      },
      removeItem: (key: string) => {
        memory.delete(key);
      },
      clear: () => {
        memory.clear();
      },
    },
    configurable: true,
  });
} catch {
  // Ignore — the property is not overridable in this environment.
}
