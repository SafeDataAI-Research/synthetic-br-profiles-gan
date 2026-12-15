import { describe, expect, it } from "vitest";

import { apiUrl, resolveApiBaseUrl } from "./client";

describe("api client URL resolution", () => {
  it("usa mesma origem em produção quando VITE_API_BASE_URL não é informado", () => {
    expect(resolveApiBaseUrl(undefined, false)).toBe("");
    expect(apiUrl("/api/health", "")).toBe("/api/health");
    expect(apiUrl("/api/generations", "")).toBe("/api/generations");
  });

  it("preserva fallback local 127.0.0.1:8000 durante desenvolvimento Vite", () => {
    expect(resolveApiBaseUrl(undefined, true)).toBe("http://127.0.0.1:8000");
    expect(apiUrl("/api/health", "http://127.0.0.1:8000")).toBe("http://127.0.0.1:8000/api/health");
  });

  it("evita barras duplicadas e prefixo /api/api quando configurado explicitamente", () => {
    expect(resolveApiBaseUrl("", true)).toBe("");
    expect(resolveApiBaseUrl("/api/", false)).toBe("");
    expect(apiUrl("/api/models", "https://dados.exemplo.edu.br/")).toBe("https://dados.exemplo.edu.br/api/models");
    expect(apiUrl("/api/models", "https://dados.exemplo.edu.br/api")).toBe("https://dados.exemplo.edu.br/api/models");
  });
});
