import pytest

from queryguard.schema import RELATIONS, discover_schema


@pytest.mark.postgres
def test_discovers_authorized_relations_and_keys(postgres):
    schema = discover_schema()
    assert schema.names == frozenset(RELATIONS)
    relations = {relation.name: relation for relation in schema.relations}
    assert relations["orders"].primary_key == ("id",)
    assert {
        (fk.columns, fk.target_table, fk.target_columns) for fk in relations["orders"].foreign_keys
    } == {
        (("customer_id",), "customers", ("id",)),
        (("branch_id",), "branches", ("id",)),
    }
    assert relations["payments"].primary_key == ("order_id",)
    assert any(
        column.name == "ordered_on" and column.data_type == "date"
        for column in relations["orders"].columns
    )
    context = schema.prompt_context()
    assert "FK: (customer_id) -> customers(id)" in context
    assert "Cancelled orders contribute only" in context
    assert "pg_catalog" not in context
    assert "information_schema" not in context
