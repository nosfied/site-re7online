import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

const source = fs.readFileSync(new URL("./page.tsx", import.meta.url), "utf8");

test("contractual console invalidates stale snapshots and distinguishes every operator state", () => {
  assert.ok((source.match(/setContractualReport\(null\)/g) ?? []).length >= 3);
  for (const state of ["Carregando a fotografia selecionada", "Configuração contratual ausente",
    "Configuração contratual inválida", "Evidência insuficiente", "Apuração válida",
    "Competência fechada por autoridade autenticada", "Falha ao carregar a apuração contratual"]) {
    assert.ok(source.includes(state), state);
  }
});
