from datetime import date

import duckdb
import pytest

from pergunte.motivos import CATEGORIAS, SEM_MOTIVO, build_rows, classify_all, motivo_informado, ultima_paralisacao


@pytest.mark.parametrize("texto", ["", None, "   ", "Paralisada", "PARALISADA ", "Paralisada.", "Justificativa enviada por anexo"])
def test_placeholder_texts_are_not_reasons(texto):
    # in Obrasgov, 557 of 856 stalled works carry only the word "Paralisada" as their justification
    assert not motivo_informado(texto)


def test_real_text_is_a_reason():
    assert motivo_informado("RECURSOS ORÇAMENTÁRIOS INSUFICIENTES")


def test_latest_stoppage_wins_and_cancellations_are_ignored():
    rows = [
        ("A", date(2024, 1, 1), "Paralisada", "Chuvas"),
        ("A", date(2025, 3, 1), "Paralisada", "Fim da vigência contratual"),
        ("A", date(2026, 1, 1), "Cancelada", "Cancelada pelo órgão"),
        ("B", date(2023, 5, 1), "Paralisada", "Paralisada"),
    ]
    last = ultima_paralisacao(rows)
    assert last["A"] == (date(2025, 3, 1), "Fim da vigência contratual")
    assert last["B"] == (date(2023, 5, 1), "Paralisada")


def test_classify_all_batches_and_falls_back_to_outro():
    seen = []

    def fake(batch):
        seen.append(len(batch))
        return ["recursos" if "RECURSO" in t.upper() else "invalida" for t in batch]

    out = classify_all(["Recursos insuficientes"] * 3 + ["algo estranho"] * 2, fake, batch_size=2)
    assert seen == [2, 2, 1]
    assert out == ["recursos", "recursos", "recursos", "outro", "outro"]


def test_build_rows_covers_every_stalled_work():
    obras = ["A", "B", "C"]
    last = {"A": (date(2025, 3, 1), "Fim da vigência contratual"), "B": (date(2023, 5, 1), "Paralisada")}
    rows = build_rows(obras, last, lambda textos: ["contrato_prazo"] * len(textos))
    by_id = {r[0]: r for r in rows}
    assert by_id["A"] == ("A", date(2025, 3, 1), "Fim da vigência contratual", True, "contrato_prazo")
    assert by_id["B"] == ("B", date(2023, 5, 1), "Paralisada", False, "nao_informado")
    assert by_id["C"] == ("C", None, None, False, "nao_informado")


def test_categories_are_a_closed_list():
    assert "nao_informado" not in CATEGORIAS  # reserved for works without a written reason
    assert "outro" in CATEGORIAS and len(CATEGORIAS) == 9


def test_seed_table_matches_the_stalled_works(tmp_path):
    from pathlib import Path

    seed = Path(__file__).parents[1] / "data_seed" / "motivos_obra.parquet"
    con = duckdb.connect()
    n_obras = con.execute("SELECT count(*) FROM 'data_seed/obras.parquet'".replace("data_seed", str(seed.parent))).fetchone()[0]
    n, n_inf = con.execute(f"SELECT count(*), count(*) FILTER (WHERE motivo_informado) FROM '{seed}'").fetchone()
    assert n == n_obras
    assert 0 < n_inf < n
    cats = {c for (c,) in con.execute(f"SELECT DISTINCT categoria FROM '{seed}'").fetchall()}
    assert cats <= set(CATEGORIAS) | {"nao_informado"}


def test_text_that_states_no_reason_counts_as_not_informed():
    # seen in the data: "Situação atualizada via SUPRA", a description of the work instead of a reason
    obras = ["A", "B"]
    last = {"A": (date(2025, 3, 1), "Situação atualizada via SUPRA"), "B": (date(2025, 1, 1), "Falta de recurso")}
    rows = {r[0]: r for r in build_rows(obras, last, lambda t: [SEM_MOTIVO, "recursos"])}
    assert rows["A"][3:] == (False, "nao_informado")
    assert rows["B"][3:] == (True, "recursos")


def test_classify_all_keeps_sem_motivo():
    assert classify_all(["x"], lambda b: [SEM_MOTIVO]) == [SEM_MOTIVO]
