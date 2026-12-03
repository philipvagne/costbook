from scripts.export_openapi import OUTPUT, openapi_text


def test_committed_openapi_file_is_up_to_date():
    """If this fails: run `python -m scripts.export_openapi` and then `npm run gen:api`."""
    assert OUTPUT.read_bytes().decode("utf-8") == openapi_text()
