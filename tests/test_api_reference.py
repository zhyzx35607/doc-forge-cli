from pathlib import Path

from doc_forge.api_reference import generate_reference


def test_local_schema_refs_parameters_and_safe_curl(tmp_path: Path) -> None:
    schema_file = tmp_path / "schemas.yaml"
    schema_file.write_text(
        "components:\n  schemas:\n    Pet:\n      type: object\n      description: A pet.\n      properties:\n        name:\n          type: string\n",
        encoding="utf-8",
    )
    spec = tmp_path / "openapi.yaml"
    spec.write_text(
        """openapi: 3.0.3
info: {title: Pets API}
servers: [{url: https://api.example.test/v1}]
paths:
  /pets/{petId}:
    get:
      operationId: get-pet
      tags: [Pets]
      parameters:
        - {name: petId, in: path, required: true, example: 'A/B', schema: {type: string}}
        - {name: search, in: query, example: 'red fox', schema: {type: string}}
        - {name: api_key, in: query, example: do-not-copy, schema: {type: string}}
      responses:
        '200':
          description: Found
          content:
            application/json:
              schema: {$ref: './schemas.yaml#/components/schemas/Pet'}
              example: {name: Momo, password: never-copy}
    post:
      operationId: create-pet
      tags: [Pets]
      requestBody:
        content:
          application/json:
            example: {name: Momo, api_key: never-copy-this-either}
      responses:
        '201': {description: Created}
""",
        encoding="utf-8",
    )

    pages = generate_reference(spec)
    endpoint = pages["tags/pets/get-pet.md"]
    assert "[Pet](../../schemas/pet.md)" in endpoint
    assert "| `petId` | path | string | yes |" in endpoint
    assert "| `search` | query | string | no |" in endpoint
    assert "https://api.example.test/v1/pets/A%2FB?search=red+fox&api_key=YOUR_API_KEY" in endpoint
    assert "do-not-copy" not in endpoint
    assert "never-copy" not in endpoint
    assert "Content-Type: Authorization" not in endpoint
    assert "A pet." in pages["schemas/pet.md"]
    create_endpoint = pages["tags/pets/create-pet.md"]
    assert '"api_key": "<redacted>"' in create_endpoint
    assert "never-copy-this-either" not in create_endpoint
