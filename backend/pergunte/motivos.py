"""Why stalled works stopped: one row per stalled work, with its latest written reason grouped into a fixed category.

Obrasgov stores the reason as free text, and for most works it is only the word "Paralisada" (557 of 856 on
2026-12-16). Free text can't be ranked in SQL, so the real reasons are classified once, offline, here; the agent
then counts categories and always says for how many works a reason was written.

    uv run --env-file .env python -m pergunte.motivos --seed data_seed
"""

import argparse
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Callable, Literal

import duckdb
from pydantic import BaseModel

CATEGORIAS: dict[str, str] = {
    "empresa_contratada": "problema com a empresa contratada (abandono, falência, desistência, distrato, baixa capacidade)",
    "recursos": "falta de recursos, de repasse ou de orçamento",
    "tecnico_projeto": "problema técnico, de projeto, de execução ou de qualidade",
    "contrato_prazo": "contrato ou convênio vencido, prazo esgotado, trâmites ou aditivos contratuais",
    "licitacao": "licitação deserta, fracassada, anulada ou nova licitação",
    "clima": "chuvas, enchentes ou condições climáticas",
    "juridico_controle": "decisão judicial, parecer jurídico, órgão de controle (TCU, CGU, MP) ou auditoria",
    "terreno_licenca": "terreno, desapropriação, titularidade da área ou licença ambiental",
    "outro": "qualquer outro motivo",
}
NAO_INFORMADO = "nao_informado"
# the classifier's answer for text that names no reason (a status, a system note, a description of the work)
SEM_MOTIVO = "sem_motivo"
_PLACEHOLDER = re.compile(r"^(paralisad[ao]|justificativa enviada (por|em) anexo)[.!]?$")


def _norm(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.lower())
    return " ".join("".join(c for c in texto if not unicodedata.combining(c)).split())


def motivo_informado(texto: str | None) -> bool:
    return bool(texto and texto.strip()) and not _PLACEHOLDER.match(_norm(texto))


def ultima_paralisacao(rows) -> dict[str, tuple[date | None, str | None]]:
    """Latest 'Paralisada' record per work. rows: (id_obra, data, situacao, justificativa)."""
    last: dict[str, tuple[date | None, str | None]] = {}
    for id_obra, data, situacao, justificativa in sorted(rows, key=lambda r: (r[1] or date.min)):
        if situacao == "Paralisada":
            last[id_obra] = (data, justificativa)
    return last


def classify_all(textos: list[str], classify_batch: Callable[[list[str]], list[str]], batch_size: int = 25) -> list[str]:
    out: list[str] = []
    for i in range(0, len(textos), batch_size):
        batch = textos[i : i + batch_size]
        cats = classify_batch(batch)
        if len(cats) != len(batch):
            cats = ["outro"] * len(batch)
        out.extend(c if c in CATEGORIAS or c == SEM_MOTIVO else "outro" for c in cats)
    return out


def build_rows(obras: list[str], last: dict, classify: Callable[[list[str]], list[str]]) -> list[tuple]:
    informed = [o for o in obras if o in last and motivo_informado(last[o][1])]
    cats = dict(zip(informed, classify([last[o][1] for o in informed]))) if informed else {}
    cats = {o: c for o, c in cats.items() if c != SEM_MOTIVO}
    rows = []
    for o in obras:
        data, texto = last.get(o, (None, None))
        ok = o in cats
        rows.append((o, data, texto, ok, cats[o] if ok else NAO_INFORMADO))
    return rows


def claude_classifier(model: str = "claude-haiku-5-5") -> Callable[[list[str]], list[str]]:
    from pergunte.llm import ClaudeLLM

    Categoria = Literal[(*CATEGORIAS, SEM_MOTIVO)]  # type: ignore[valid-type]

    class _Item(BaseModel):
        indice: int
        categoria: Categoria

    class _Saida(BaseModel):
        itens: list[_Item]

    llm = ClaudeLLM(model=model)
    system = [{
        "type": "text",
        "text": "Classifique cada justificativa de paralisação de obra pública em exatamente uma categoria. "
        "Use a categoria do motivo principal. Responda com o índice de cada texto e a categoria.\n\n"
        + "\n".join(f"- {k}: {v}" for k, v in CATEGORIAS.items())
        + f"\n- {SEM_MOTIVO}: o texto não informa o motivo (só repete a situação, é nota de sistema, "
        "descreve a obra ou remete a um anexo)",
    }]

    def classify_batch(batch: list[str]) -> list[str]:
        user = "\n".join(f"<texto indice={i}>{t[:600]}</texto>" for i, t in enumerate(batch))
        out, _ = llm._call(system, user, _Saida, max_tokens=4000)
        by_index = {item.indice: item.categoria for item in out.itens}
        return [by_index.get(i, "outro") for i in range(len(batch))]

    return classify_batch


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=Path, default=Path("data_seed"))
    p.add_argument("--model", default="claude-haiku-5-5")
    args = p.parse_args()
    con = duckdb.connect()
    obras = [r[0] for r in con.execute(f"SELECT id FROM '{args.seed / 'obras.parquet'}' ORDER BY id").fetchall()]
    hist = con.execute(f"SELECT id_obra, data, situacao, justificativa FROM '{args.seed / 'paralisacoes.parquet'}'").fetchall()
    rows = build_rows(obras, ultima_paralisacao(hist), lambda t: classify_all(t, claude_classifier(args.model)))
    con.execute(
        "CREATE TABLE motivos_obra (id_obra VARCHAR, data_paralisacao DATE, justificativa VARCHAR, "
        "motivo_informado BOOLEAN, categoria VARCHAR)"
    )
    con.executemany("INSERT INTO motivos_obra VALUES (?, ?, ?, ?, ?)", rows)
    out = args.seed / "motivos_obra.parquet"
    con.execute(f"COPY motivos_obra TO '{out}' (FORMAT parquet, COMPRESSION zstd)")
    for cat, n in con.execute("SELECT categoria, count(*) FROM motivos_obra GROUP BY 1 ORDER BY 2 DESC").fetchall():
        print(f"{cat:20} {n}")


if __name__ == "__main__":
    main()
