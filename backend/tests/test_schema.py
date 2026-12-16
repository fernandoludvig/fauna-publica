from pergunte import schema_prompt
from pergunte.load import COLUMNS


def test_schema_mentions_traps():
    text = schema_prompt()
    for needle in ["valor_pago", "estorno", "negativ", "strip_accents", "Sem informação", "SEM EMENDA"]:
        assert needle in text, needle


def test_schema_lists_every_column():
    text = schema_prompt()
    for _, name in COLUMNS:
        assert f"`{name}`" in text, name
