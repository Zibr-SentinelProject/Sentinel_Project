"""R1, search: remove the defences of the search query and check that the tests notice. Run from the project root."""
import sys

from neg_generic import run

SEARCH_OLD = '''        if text:
            pattern = "%" + escape_like(text) + "%"
            conditions.append(
                f"(i.title LIKE %s ESCAPE '{LIKE_ESCAPE}' OR i.description LIKE %s ESCAPE '{LIKE_ESCAPE}')"
            )
            params.append(pattern)
            params.append(pattern)
'''
SEARCH_NEW = '''        if text:
            conditions.append(f"(i.title LIKE '%{text}%' OR i.description LIKE '%{text}%')")
'''
ORDER_OLD = '''        sort_column = SORT_COLUMNS.get(sort, SORT_COLUMNS[DEFAULT_SORT])
        sort_direction = direction if direction in SORT_DIRECTIONS else DEFAULT_DIRECTION
'''
ORDER_NEW = '''        sort_column = sort or "i.open_date"
        sort_direction = direction or "DESC"
'''
REPOSITORY = "app/repositories/incident_repo.py"
UNIT = "tests/unit/test_incident_repo.py::"
SECURITY = "tests/security/test_r1_search_injection.py::"

CONTROLS = [
    ("NC-1", "the search text is pasted into the SQL",
     [(REPOSITORY, SEARCH_OLD, SEARCH_NEW)],
     [UNIT + "test_search_text_is_a_parameter_with_the_wildcards_escaped",
      SECURITY + "test_the_search_text_travels_as_a_parameter"]),
    ("NC-2", "sort and dir go into the SQL without a list of allowed values",
     [(REPOSITORY, ORDER_OLD, ORDER_NEW)],
     [UNIT + "test_search_falls_back_to_the_default_order_for_anything_else",
      SECURITY + "test_a_payload_in_the_order_is_replaced_by_the_default"]),
]

if __name__ == "__main__":
    sys.exit(run(CONTROLS))
