# Add an OpenAPI reference

Doc Forge can turn a local OpenAPI 3.x document into endpoint pages in this handbook. The source document stays alongside your project, and the generated Markdown lives in the handbook's `api-reference/` section.

## Generate and build

From the project root, choose the base URL readers should see in curl examples:

```sh
uv run doc-forge api-reference examples/api-reference/openapi.yaml \
  --handbook examples/handbook --base-url https://api.example.test/v1
uv run doc-forge build examples/handbook --out dist/handbook
```

The command accepts local JSON and YAML documents. It does not fetch remote specifications, call endpoints, or put credentials into examples. Use your own base URL if it differs from the sample. Endpoint pages join the ordinary page navigation and link to their schema pages.

## Keep your pages

Generated pages are grouped in `api-reference/`. Run the generator again after updating the specification; handwritten pages elsewhere in the handbook remain in place. Keep your OpenAPI source file outside that generated directory.

The repository's CC0-licensed Notes API sample is at `examples/api-reference/openapi.yaml`.
