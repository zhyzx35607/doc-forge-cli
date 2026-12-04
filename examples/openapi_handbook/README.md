# Generate an API handbook

This OpenAPI 3.1 sample describes the Trailhead API. It includes two tags, bearer authentication, query, path and header parameters, documented request and response examples, reusable schemas, nullable properties, and a recursive activity schema.

## Quickstart

From the repository root, generate editable Markdown pages and build them as a browsable handbook:

```sh
doc-forge openapi examples/openapi_handbook/openapi.yaml \
  --out /tmp/trailhead-handbook \
  --base-url https://api.example.test/v1
doc-forge build /tmp/trailhead-handbook --out /tmp/trailhead-site --serve
```

The first command writes ordinary Markdown pages grouped by the specification's tags, linked schema pages, and a generation report. Edit those pages like the rest of a Doc Forge handbook, then run `doc-forge build` whenever you want to publish your edits. The second command builds and opens the site in a browser; press Ctrl-C to stop its local server.

Choose `--base-url` for the server readers should see in generated curl examples. The examples use placeholders such as `${API_TOKEN}` for credentials; replace them in your own terminal when trying a request. Doc Forge does not call the API. Values synthesized because the specification has no example are labeled as generated examples in the handbook so readers can distinguish them from values supplied by the API author.

## Open the source directly

The generated files are intentionally editable. Start with the generated index and endpoint pages, update the Markdown to add operational context, and rebuild from the generated handbook directory. Keep your original OpenAPI document alongside your project so you can regenerate when its contract changes.

OpenAPI references that point to local files or local JSON Pointers can be turned into linked schema pages. External references are reported in the generated report because Doc Forge does not fetch them or invent their contents. Add the missing schema details to your handbook by hand when readers need them.

The sample document is dedicated to the public domain under CC0 1.0; see [LICENSE](LICENSE).
